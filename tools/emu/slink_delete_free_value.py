# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045be90 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slink_delete_free_value.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045be90

0x45be90..0x45befa (106 bytes, 44 instructions), disassembled 2026-12-05:

    PUSH EBP; MOV EBP,ESP; MOV EAX,[ebp+0x8]; TEST EAX,EAX; JZ null
    MOV ECX,EAX; JMP pre
    null: ADD ECX,0x4
    pre: MOV ECX,[ecx+0x4]; XOR EDX,EDX; TEST ECX,ECX; SETLE DL; PUSH EDI
    SUB EDX,0x1; AND EDX,ECX; MOV EDI,EDX; MOV EDX,[eax]; TEST EDX,EDX; JZ free
    PUSH ESI; MOV ESI,[eax+0x4]; TEST ESI,ESI; JGE adjust; NOT ESI; JMP store
    adjust: MOV ECX,EAX; SUB ECX,[edx+0x4]; ADD ESI,ECX
    store: MOV [esi],edx; MOV ECX,[eax]; MOV EDX,[eax+0x4]
    MOV [ecx+0x4],edx; MOV [eax],0x0; MOV [eax+0x4],0x0; POP ESI
    free: PUSH 0x0; PUSH -0x2; PUSH 0x711480; PUSH EAX; CALL 0x412650
    MOV EAX,EDI; POP EDI; POP EBP; RET 0x4

One stack word is the node (`ret 4`, so the function cleans it). `ECX` is read
only on the zero-argument arm: there `ECX = ECX + 4` and the value word comes
from `[ECX + 4]`, that is `[ecx_on_entry + 8]`; on the other arm `ECX` is the
node and the value word is the node's `+4`. The value word is clamped: `EDI`
takes it when it is positive as a signed word, else 0. With a non-zero `+0` the
node is unlinked: the `+4` is read again, the write address is its complement
when that `+4` is negative and `+4 + node - [link + 4]` when it is not, the link
is stored at that address, then `+0` and `+4` are read again and the second read
goes to `[link + 4]` (the link as just re-read), and the node becomes 0, 0.
`0x412650` (`SMemFree`) then runs with four stack words (the node, 0x711480
`".?AUTALLOCREC@@"`, -2, 0) and pops them (`ret 0x10`); `ECX` at that call is
the node's `+0` as re-read after the first store on the unlink path, the value
word on the path that skips it. The clamped value is the return value, not the
node.

Frame: `PUSH EBP` on entry, `PUSH EDI` before the clamp, `PUSH ESI` only on the
unlink path with its `POP ESI` before the free, then `POP EDI`, `POP EBP` and
`ret 4`, so ESP ends 8 above the entry ESP and the registers ESI, EDI and EBP
come back as they went in.

Watched memory is the 512-byte arena (the node, the link, the value word the
zero-argument arm reads and the addresses the first store can land on), the two
pages at 0x0 and 0x7fffffff (the node of the zero-argument arm, and what the
`+4` values 0xffffffff and 0x80000000 complement to), the 0x40 bytes at the ESP
the `ret 4` leaves (above the entry ESP) and the saved ESI, EDI and EBP.
`0x412650` is hooked: it records the `ECX` and the four words it is entered with
and answers a fresh word the function discards. `--mutation-check` plants one
defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45BE90
NAME = "slink_delete_free_value"
FREE = 0x412650           # SMemFree, pops its 4 words
TAG = 0x711480            # ".?AUTALLOCREC@@", read from the image
M32 = 0xFFFFFFFF
LINE = (-2) & M32         # the -2 word of the free
ARENA = 512
OFF_NODE = 16             # the node of the non-zero-argument arm
OFF_LINK = 64             # the link, read for its +0 and its +4
OFF_VALUE = 96            # the value word the zero-argument arm reads
OFF_TARGET = 192          # where the first store lands by default
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8     # emu.call pushes RET_MAGIC and the one argument
ESP_AFTER_RET = ENTRY_ESP + 4 + 4                # POP EDI, POP EBP and ret 4
SENTINEL = 0x5A5A5A5A
SCRATCH = ((0x0, 0x1000), (0x7FFFF000, 0x2000))    # the zero-argument node and the complements
SCRATCH_BLANK = tuple(struct.pack("<%dI" % (size // 4), *([SENTINEL] * (size // 4)))
                      for _, size in SCRATCH)
SAVED_ESI = 0x22222222                    # the incoming ESI
SAVED_EDI = 0x55555555                    # the incoming EDI, pushed and popped
SAVED_EBP = 0x44444444                    # the incoming EBP
SAVED_ECX = 0x99999999                    # the incoming ECX, read on the zero-argument arm only
LINK_WORD = 0x33333333                    # the link's +0, unread here
WORDS = ARENA // 4
BLANK = struct.pack("<%dI" % WORDS, *([SENTINEL] * WORDS))
COMPLEMENT = None            # the case asks for a +4 whose complement is the target
TARGETS = (OFF_TARGET, OFF_TARGET + 4, OFF_NODE, OFF_NODE + 4, OFF_LINK, OFF_LINK + 4)
ARENA_BASE = [0]              # the rig's arena, set before the model runs


class Pages:
    """The watched pages as bytes: reads and writes by address, writes that fall
    outside them dropped."""

    def __init__(self, specs):
        self.pages = [(base, size, bytearray(blank(size))) for base, size in specs]

    def get(self, address):
        for base, size, data in self.pages:
            if base <= address <= base + size - 4:
                return struct.unpack_from("<I", data, address - base)[0]
        return 0

    def put(self, address, value):
        for base, size, data in self.pages:
            if base <= address <= base + size - 4:
                data[address - base:address - base + 4] = struct.pack("<I", value & M32)
                return

    def images(self):
        return tuple(bytes(data) for _, _, data in self.pages)


def blank(size):
    return struct.pack("<%dI" % (size // 4), *([SENTINEL] * (size // 4)))


def signed(word):
    """A dword as a signed value, the way the TEST / SETLE and TEST / JGE pairs read it."""
    return word - 0x100000000 if word >= 0x80000000 else word


class Rig:
    """One emulator with the arena, the two scratch pages and the hooked free."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        for base, size in SCRATCH:
            self.machine.mu.mem_map(base, size, UC_PROT_ALL)
        self.freed = ()
        self.answers = random.Random(0)
        self.machine.hook(FREE, self.on_free, 4)

    def on_free(self, e):
        """0x412650: records the ECX and the four stack words it is entered with
        and answers a fresh word the function discards."""
        self.freed += ((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1),
                        e.arg(2), e.arg(3)),)
        return self.answers.getrandbits(32)

    def run(self, case, seed):
        """Call the traced function; return what it did and left behind."""
        pages, _, _, _ = layout(self.arena, case)
        machine = self.machine
        for (base, _size, _), image in zip(pages.pages, pages.images(), strict=True):
            machine.mu.mem_write(base, image)
        for offset in range(0, 0x40, 4):           # the words above the entry ESP
            machine.w32(SP_INIT + offset, SENTINEL)
        self.freed = ()
        self.answers = random.Random(seed)
        # the zero-argument arm reads its value word through ECX + 8
        ecx = (self.arena + OFF_VALUE - 8) if case[0] else SAVED_ECX
        machine.call(FUNC, 0 if case[0] else self.arena + OFF_NODE, ecx=ecx,
                     limit=CALL_LIMIT, regs=dict(esi=SAVED_ESI, edi=SAVED_EDI,
                                                ebp=SAVED_EBP))
        return {
            "image": machine.read(self.arena, ARENA),
            "scratch": tuple(machine.read(base, size) for base, size in SCRATCH),
            "freed": self.freed,
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "saved": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)),
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, 0x40, 4)),
        }


def layout(base, case):
    """The pages the case sets up: a blank arena, the node's two words, the link
    and its `+4` that puts the write where the case asks, and the value word the
    zero-argument arm reads. Shared by the rig and the model as the description of
    the input."""
    null_arg, link_zero, raw, target_off, delta, pre_raw = case
    pages = Pages(((base, ARENA),) + SCRATCH)
    node = 0 if null_arg else base + OFF_NODE
    link = 0 if link_zero else base + OFF_LINK
    where = base + target_off + delta
    held = ((~where) & M32) if raw is COMPLEMENT else raw
    pages.put(node, link)                # the node's +0
    pages.put(node + 4, held)            # the node's +4
    pages.put(base + OFF_VALUE, pre_raw)
    if link:
        pages.put(link, LINK_WORD)
        # the adjustment arm reads this +4; the complement arm leaves it unread
        pages.put(link + 4, SENTINEL if signed(held) < 0 else (held + node - where) & M32)
    return pages, node, link, where


def fixed_cases():
    """(the zero-argument arm, the node's `+0` is 0, the node's `+4`, the target's
    offset in the arena, the extra shift, the value word of the zero-argument
    arm). The sign tests are walked from both sides: a `+4` of 0, 1 or 0x7fffffff
    (the clamp's zero and the adjustment arm, its largest value) against
    0x80000000 or 0xffffffff (the clamp's other zero and the complement arm, its
    smallest and its largest) or the complement of a target inside the arena. The
    targets include the node's own two words, where the order of the stores shows,
    and the link's `+4`, which the first store lands on before the second read."""
    cases = []
    for link_zero in (0, 1):
        for raw in (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, COMPLEMENT):
            for target in TARGETS:
                for delta in (0, 4):
                    cases.append((0, link_zero, raw, target, delta, 0))
    for link_zero in (0, 1):
        for pre in (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF):
            for target in (OFF_TARGET, OFF_NODE, OFF_NODE + 4, OFF_LINK + 4):
                cases.append((1, link_zero, COMPLEMENT, target, 0, pre))
        cases.append((1, link_zero, 1, OFF_TARGET, 0, 0))
        cases.append((1, link_zero, 0x80000000, OFF_TARGET, 0, 0x7FFFFFFF))
    return cases


def random_case(rng):
    """A zero-argument case one time in eight, a link of 0 one time in five, and
    the write address on the adjustment arm, on the complement arm or in one of the
    two scratch pages."""
    null_arg = 1 if rng.getrandbits(3) == 0 else 0
    link_zero = 1 if rng.getrandbits(5) == 0 else 0
    arm = rng.choice(("adjust", "adjust", "complement", "high", "low"))
    if arm == "adjust":
        raw = rng.getrandbits(31)
    elif arm == "complement":
        raw = COMPLEMENT
    elif arm == "high":
        raw = (~rng.randrange(SCRATCH[1][0], SCRATCH[1][0] + SCRATCH[1][1] - 4)) & M32
    else:
        raw = (~rng.randrange(SCRATCH[0][0], SCRATCH[0][0] + SCRATCH[0][1] - 4)) & M32
    if rng.getrandbits(4) == 0:
        raw = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF))
    if null_arg:
        pre = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)))
    else:
        pre = 0
    return (null_arg, link_zero, raw, rng.choice(TARGETS), rng.choice((0, 4)), pre)


def model(case, mutation=None):
    """What the traced function should do, from the disassembly only. Writes that
    a defect sends outside the watched pages are dropped, so the images show the
    difference."""
    base = ARENA_BASE[0]
    pages, node, link, where = layout(base, case)
    # ECX on entry decides where the value word comes from on the zero-argument arm
    source = (base + OFF_VALUE - 4) if case[0] else node
    if mutation == "value_one_word_high":
        source += 4                                # bug: [ecx + 8] instead of [ecx + 4]
    elif mutation == "value_from_node_word":
        source = node                              # bug: the node's +4 on both arms
    held = pages.get(source + 4)                   # MOV ECX,[ecx+0x4]
    if mutation == "value_unclamped":
        value = held                               # bug: the SETLE / SUB / AND dropped
    elif mutation == "value_mask":
        value = held & 0x7FFFFFFF                  # bug: a mask instead of the signed test
    elif mutation == "value_complement":
        value = ((~held) & M32) if signed(held) <= 0 else held     # bug: NOT instead of 0
    elif mutation == "value_test_ge":
        value = held if signed(held) < 0 else 0    # bug: the test read the other way
    else:
        value = held if signed(held) > 0 else 0    # SETLE DL; SUB EDX,1; AND EDX,ECX
    prev = pages.get(node)                         # MOV EDX,[eax]
    unlink = prev != 0
    if mutation == "link_test_dropped":
        unlink = True                              # bug: the TEST / JZ pair dropped
    elif mutation == "link_test_inverted":
        unlink = prev == 0                         # bug: the arms swapped
    ecx_at_call = held
    if unlink:
        key = pages.get(node + 4)                  # MOV ESI,[eax+0x4]
        negative = key >= 0x80000000               # TEST ESI,ESI; JGE adjust
        if mutation == "sign_test_inverted":
            negative = not negative                # bug: the JGE read the other way
        if negative:
            spot = (~key) & M32                    # NOT ESI
        else:
            step = pages.get(link + 4)             # SUB ECX,[edx+0x4]
            spot = (key + node - step) & M32       # ADD ESI,ECX
            if mutation == "adjustment_dropped":
                spot = key                         # bug: the SUB / ADD pair skipped
            elif mutation == "adjustment_sign":
                spot = (key - node + step) & M32   # bug: the signs the other way
            elif mutation == "adjustment_from_node":
                spot = (key + node - key) & M32    # bug: the node's +4, not the link's
        if mutation == "first_store_one_word_high":
            spot += 4                              # bug: one dword past the address
        if mutation == "first_store_dropped":
            pass                                   # bug: MOV [esi],edx skipped
        elif mutation == "first_store_value":
            pages.put(spot, value)                 # bug: the clamped value stored
        else:
            pages.put(spot, prev)                  # MOV [esi],edx
        # the node's two words are read again after that store
        early = mutation == "second_store_reread_early"
        again_prev = prev if early else pages.get(node)
        again_key = key if early else pages.get(node + 4)
        if mutation == "second_store_dropped":
            pass                                   # bug: MOV [ecx+0x4],edx skipped
        elif mutation == "second_store_word_low":
            pages.put(again_prev, again_key)       # bug: the link's +0 instead of its +4
        else:
            pages.put(again_prev + 4, again_key)   # MOV [ecx+0x4],edx
        if mutation == "node_not_zeroed":
            pass                                   # bug: the two zero stores skipped
        elif mutation == "node_half_zeroed":
            pages.put(node, 0)                     # bug: only MOV [eax],0
        else:
            pages.put(node, 0)                     # MOV [eax],0
            pages.put(node + 4, 0)                 # MOV [eax+4],0
        ecx_at_call = again_prev
    if mutation == "free_never":
        freed = ()                                 # bug: the call skipped
    else:
        word = (node + 4) if mutation == "free_arg_is_node_plus_four" else node
        words = (word, TAG, LINE, 0)
        if mutation == "free_tag_sibling":
            words = (word, 0x6CC824, LINE, 0)      # bug: the "delete" tag of FUN_0045be30
        elif mutation == "free_line_sibling":
            words = (word, TAG, (-1) & M32, 0)     # bug: the -1 of FUN_0045be30
        elif mutation == "free_flags_one":
            words = (word, TAG, LINE, 1)           # bug: the last word is 1
        ecx_word = held if mutation == "free_ecx_is_value" else ecx_at_call
        freed = ((ecx_word,) + words,)
    returned = value
    if mutation == "returned_node":
        returned = node                            # bug: the node, as FUN_0045be30 returns it
    elif mutation == "returned_zero":
        returned = 0                               # bug: EAX cleared before the ret
    elif mutation == "returned_link":
        returned = link                            # bug: the link instead
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP - 4                        # bug: the two POPs dropped
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                        # bug: the ret 4 ignored
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 4                    # bug: one word too many popped
    saved = (SAVED_ESI, SAVED_EDI, SAVED_EBP)
    if mutation == "esi_not_restored":
        saved = (0, SAVED_EDI, SAVED_EBP)          # bug: the PUSH / POP ESI pair dropped
    elif mutation == "edi_not_restored":
        saved = (SAVED_ESI, 0, SAVED_EBP)          # bug: the PUSH / POP EDI pair dropped
    elif mutation == "ebp_not_restored":
        saved = (SAVED_ESI, SAVED_EDI, 0)          # bug: the PUSH / POP EBP pair dropped
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (node,)        # bug: a word above the entry ESP
    elif mutation == "scratch_written":
        pages.put(where, SENTINEL)                 # bug: a stray store in a scratch page
    return {
        "image": pages.images()[0],
        "scratch": pages.images()[1:],
        "freed": freed,
        "returned": returned,
        "esp": esp,
        "saved": saved,
        "above": above,
    }


MUTATIONS = (
    "value_one_word_high", "value_from_node_word", "value_unclamped",
    "value_mask", "value_complement", "value_test_ge", "link_test_dropped",
    "link_test_inverted", "sign_test_inverted", "adjustment_dropped",
    "adjustment_sign", "adjustment_from_node", "first_store_dropped",
    "first_store_value", "first_store_one_word_high", "second_store_dropped",
    "second_store_word_low", "second_store_reread_early", "node_not_zeroed",
    "node_half_zeroed", "free_never", "free_tag_sibling", "free_line_sibling",
    "free_flags_one", "free_ecx_is_value", "free_arg_is_node_plus_four",
    "returned_node", "returned_zero", "returned_link", "esi_not_restored",
    "edi_not_restored", "ebp_not_restored", "frame_not_popped",
    "ret_no_cleanup", "ret_extra_cleanup", "above_frame_written",
    "scratch_written",
)

KEYS = ("image", "scratch", "freed", "returned", "esp", "saved", "above")


def check(seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    global ARENA_BASE
    ARENA_BASE = [RIG.arena]
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = RIG.run(case, seed + number)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} {NAME} did not return: eip={got['eip']:08x}"
    return None


def short(value):
    """A byte image is too long to print: show the dwords that differ."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


RIG = None


def main():
    global RIG, ARENA_BASE
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    RIG = Rig(str(exe))
    ARENA_BASE = [RIG.arena]
    difference = check(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()