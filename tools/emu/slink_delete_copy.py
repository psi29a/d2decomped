# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045be30 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slink_delete_copy.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045be30

0x45be30..0x45be80 (81 bytes, 32 instructions), disassembled 2026-12-05:

    PUSH EBP; MOV EBP,ESP; PUSH ESI; MOV ESI,ECX; MOV EDX,[ESI]
    TEST EDX,EDX; JZ flags; MOV ECX,[ESI+0x4]; TEST ECX,ECX; JGE adjust
    NOT ECX; JMP link
    adjust: MOV EAX,ESI; SUB EAX,[EDX+0x4]; ADD ECX,EAX
    link: MOV [ECX],EDX; MOV EAX,[ESI]; MOV ECX,[ESI+0x4]
    MOV [EAX+0x4],ECX; MOV [ESI],0x0; MOV [ESI+0x4],0x0
    flags: TEST byte ptr [EBP+0x8],0x1; JZ done
    PUSH 0x0; PUSH -0x1; PUSH 0x6cc824; PUSH ESI; CALL 0x412650
    done: MOV EAX,ESI; POP ESI; POP EBP; RET 0x4

`ECX` is the node and one stack word follows it, the flags, cleaned by the
function (`ret 0xc` is not here: `ret 4`). With a non-zero `+0` the node is
unlinked as `slist_unlink` with the node itself as its link: the write address is
the node's `+4` plus the node less its previous link's `+4` when that `+4` is not
negative, and the complement of the `+4` when it is; the previous link takes the
node at that address, the previous link's `+4` takes the node's `+4` as stored
afterwards, and the node becomes 0, 0. Bit 0 of the low byte of the flags word
then runs `0x412650` (`SMemFree`, the name the `slink_delete` row of
source-list.md uses) with the four stack words (the node, 0x6cc824, -1, 0); that
call leaves `ECX` as the node's `+4` read again after the stores, or as the node
itself when the unlink did not run. The node is the return value.

These 32 instructions are the body of `slink_delete` (`FUN_00420880`) with each
jump target taken relative to this function's own start.

Watched memory is the 512-byte arena of the node, of the previous link and of the
dword the write lands on, the dwords at 0 and 0x7fffffff (the two pages the
negative arm's boundary values complement to) and the 0x40 bytes above the entry
ESP. ESI and EBP are the registers the frame keeps. `0x412650` is hooked: it
records the `ECX` and the four words it is entered with and answers a fresh word
the function discards. `--mutation-check` plants one defect at a time in the
model.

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
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45BE30
NAME = "slink_delete_3"
FREE = 0x412650           # SMemFree, pops its 4 words
TAG = 0x6CC824            # "delete", read from the image
M32 = 0xFFFFFFFF
ARENA = 512
OFF_NODE = 16               # ECX: the node, unlinked with itself as its link
OFF_PREV = 64               # the previous link, read for its +4
OFF_TARGET = 192            # where the first write is expected to land
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8     # emu.call pushes RET_MAGIC and the one argument
ESP_AFTER_RET = ENTRY_ESP + 4 + 4                # POP ESI, POP EBP and ret 4
SENTINEL = 0x5A5A5A5A
SCRATCH = ((0x0, 0x1000), (0x7FFFF000, 0x2000))    # what 0xffffffff and 0x80000000 complement to
SCRATCH_BLANK = tuple(struct.pack("<%dI" % (size // 4), *([SENTINEL] * (size // 4)))
                      for _, size in SCRATCH)
SAVED_ESI = 0x22222222                    # the incoming ESI
SAVED_EBP = 0x44444444                    # the incoming EBP
PREV_WORD = 0x33333333                    # the previous link's +0, unread here
WORDS = ARENA // 4
BLANK = struct.pack("<%dI" % WORDS, *([SENTINEL] * WORDS))
COMPLEMENT = None            # the case asks for a node +4 whose complement is the target
FLAGS = (0, 1, 2, 0x100, 0x101, 0xFF, M32)     # bit 0 of the low byte, and nothing above it
TARGETS = (OFF_TARGET, OFF_TARGET + 4, OFF_NODE, OFF_NODE + 4, OFF_PREV, OFF_PREV + 4)
ARENA_BASE = [0]              # the rig's arena, set before the model runs


class Rig:
    """One emulator with the arena, the two scratch pages and the hooked free."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        self.machine.mu.mem_map(SCRATCH[0][0], SCRATCH[0][1], UC_PROT_ALL)
        self.machine.mu.mem_map(SCRATCH[1][0], SCRATCH[1][1], UC_PROT_ALL)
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
        image, node, _, _ = layout(self.arena, case)
        machine = self.machine
        machine.mu.mem_write(self.arena, bytes(image))
        for (base, _size), blank in zip(SCRATCH, SCRATCH_BLANK, strict=True):
            machine.mu.mem_write(base, blank)
        for offset in range(0, 0x40, 4):           # the words above the entry ESP
            machine.w32(SP_INIT + offset, SENTINEL)
        self.freed = ()
        self.answers = random.Random(seed)
        machine.call(FUNC, case[4], ecx=node, limit=CALL_LIMIT,
                     regs=dict(esi=SAVED_ESI, ebp=SAVED_EBP))
        return {
            "image": bytes(machine.read(self.arena, ARENA)),
            "scratch": tuple(machine.read(base, size) for base, size in SCRATCH),
            "freed": self.freed,
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "saved": tuple(machine.mu.reg_read(reg) for reg in
                          (UC_X86_REG_ESI, UC_X86_REG_EBP)),
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, 0x40, 4)),
        }


def layout(base, case):
    """The arena the case sets up: a blank arena, the node's two words, the
    previous link, its `+0` and the `+4` that makes the write land where the case
    asks. Shared by the rig and the model as the description of the input."""
    skip_prev, raw, target_off, delta, _ = case
    node = base + OFF_NODE
    prev = base + OFF_PREV if not skip_prev else 0
    where = base + target_off + delta
    stored = ((~where) & M32) if raw is COMPLEMENT else raw
    image = bytearray(BLANK)
    put(image, node, prev)
    put(image, node + 4, stored)
    if prev:
        put(image, prev, PREV_WORD)
        # on the non-negative arm the adjustment moves the write onto the target
        put(image, prev + 4,
            SENTINEL if stored >= 0x80000000 else (stored + node - where) & M32)
    return image, node, prev, where


def put(image, address, value):
    """One dword of the arena; addresses outside it are ignored."""
    offset = address - ARENA_BASE[0]
    if 0 <= offset <= ARENA - 4:
        image[offset:offset + 4] = struct.pack("<I", value & M32)


def get(image, address):
    offset = address - ARENA_BASE[0]
    return struct.unpack_from("<I", image, offset)[0] if 0 <= offset <= ARENA - 4 else 0


def store(address, value, image, pages):
    """The model's MOV [addr], value: the page that holds it, the arena, or nowhere."""
    for base, size, page in pages:
        if base <= address <= base + size - 4:
            page[address - base:address - base + 4] = struct.pack("<I", value & M32)
            return
    put(image, address, value)


def fixed_cases():
    """(the node's `+0` is 0, the node's `+4`, the target's offset in the arena,
    the extra shift, the flags word). The sign test is walked from both sides: a
    `+4` of 0, 1 or 0x7fffffff (the adjustment arm, its largest value) against
    0x80000000 or 0xffffffff (the complement arm, its smallest and its largest) or
    the complement of a target inside the arena. The targets include the node's own
    two words, where the order of the stores shows. The flags words run the last
    loop: bit 0 of the low byte against 2 and 0x100, which keep bit 0 clear while
    the word is not 0."""
    cases = []
    for skip_prev in (0, 1):
        for raw in (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, COMPLEMENT):
            for target in TARGETS:
                for delta in (0, 4):
                    cases.append((skip_prev, raw, target, delta, 1))
    for flags in FLAGS:
        cases.append((0, COMPLEMENT, OFF_TARGET, 0, flags))
        cases.append((1, COMPLEMENT, OFF_TARGET, 0, flags))
    return cases


def random_case(rng):
    """A previous link and a free four cases out of five, and the write address on
    the adjustment arm, on the complement arm or in one of the two scratch pages."""
    skip_prev = 1 if rng.getrandbits(4) == 0 else 0
    arm = rng.choice(("adjust", "adjust", "complement", "high", "low"))
    if arm == "adjust":
        raw = rng.getrandbits(31)
    elif arm == "complement":
        raw = COMPLEMENT
    elif arm == "high":
        raw = (~rng.randrange(SCRATCH[1][0], SCRATCH[1][0] + SCRATCH[1][1] - 4)) & M32
    else:
        raw = (~rng.randrange(SCRATCH[0][0], SCRATCH[0][0] + SCRATCH[0][1] - 4)) & M32
    flags = rng.choice((0, 1, 2, M32)) if rng.getrandbits(4) == 0 else rng.getrandbits(8) | 1
    return (skip_prev, raw, rng.choice(TARGETS), rng.choice((0, 4)), flags)


def model(case, mutation=None):
    """What the traced function should do, from the disassembly only. Writes that
    a defect sends outside the arena are dropped, so the image shows the
    difference."""
    skip_prev, _, _, _, flags = case
    image, node, _, _ = layout(ARENA_BASE[0], case)
    pages = [(base, size, bytearray(blank))
             for (base, size), blank in zip(SCRATCH, SCRATCH_BLANK, strict=True)]
    prev = get(image, node)
    if mutation == "prev_from_next_word":
        prev = get(image, node + 4)                   # bug: the wrong word read
    worked = bool(prev)
    if mutation == "skip_test_inverted":
        worked = not worked                            # bug: the TEST / JZ inverted
    next_word = node                # ECX at the free: the incoming ECX when it skips
    if worked:
        held = get(image, node + 4)
        if mutation == "held_from_previous":
            held = get(image, prev + 4)               # bug: the wrong word read
        if held >= 0x80000000:
            where = ~held & M32
            if mutation == "complement_is_negative":
                where = (-held) & M32                 # bug: NEG where the body has NOT
            elif mutation == "adjustment_on_complement":
                where = (where + node - get(image, prev + 4)) & M32
        else:
            base = get(image, prev + 4)
            where = (held + node - base) & M32
            if mutation == "adjustment_dropped":
                where = held                          # bug: the SUB / ADD pair skipped
            elif mutation == "adjustment_sign":
                where = (held - node + base) & M32
            elif mutation == "adjustment_from_node":
                where = (held + node - node) & M32    # bug: the node itself, not its +4
        if mutation == "where_one_word_high":
            where += 4                                # bug: one dword past the target
        if mutation == "first_store_dropped":
            pass                                      # bug: MOV [ECX],EDX skipped
        elif mutation == "first_store_next":
            store(where, held, image, pages)        # bug: the node's +4 stored
        else:
            store(where, prev, image, pages)        # MOV [ECX],EDX
        # the node's two words are read again after that store
        next_word = get(image, node + 4)     # MOV ECX,[ESI+0x4] before the zeroing
        early = mutation == "second_store_reread_early"
        again_prev = prev if early else get(image, node)
        again_held = held if early else next_word
        if mutation != "second_store_dropped":
            store(again_prev + 4, again_held, image, pages)
        if mutation == "node_not_zeroed":
            pass                                      # bug: the two zero stores skipped
        elif mutation == "node_half_zeroed":
            store(node, 0, image, pages)            # bug: only MOV [ESI],0
        else:
            store(node, 0, image, pages)            # MOV [ESI],0
            store(node + 4, 0, image, pages)        # MOV [ESI+4],0
    test = flags if mutation == "free_test_dword" else flags & 1
    if test and mutation != "free_never":
        ecx = next_word
        if mutation == "free_ecx_is_node":
            ecx = node                                # bug: ECX always the node
        words = (node, TAG, (-1) & M32, 0)
        if mutation == "free_line_word":
            words = (node, TAG, 0, 0)                 # bug: -1 becomes 0
        elif mutation == "free_tag_sibling":
            words = (node, 0x711480, words[2], 0)     # bug: the other tag in the image
        freed = ((ecx,) + words,)
    else:
        freed = ()
    returned = node
    if mutation == "returned_zero":
        returned = 0                                  # bug: EAX cleared before the ret
    elif mutation == "returned_prev":
        returned = prev                               # bug: the previous link instead
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP + 4 + 4 - 8                   # bug: the two POPs dropped
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                           # bug: the ret 4 ignored
    elif mutation == "ret_extra_cleanup":
        esp = ESP_AFTER_RET + 4                       # bug: one word too many popped
    saved = (SAVED_ESI, SAVED_EBP)
    if mutation == "esi_not_restored":
        saved = (0, SAVED_EBP)                        # bug: the PUSH / POP ESI pair dropped
    elif mutation == "ebp_not_restored":
        saved = (SAVED_ESI, 0)                        # bug: the PUSH / POP EBP pair dropped
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (node,)            # bug: a word above the entry ESP
    return {
        "image": bytes(image),
        "scratch": tuple(bytes(page) for _, _, page in pages),
        "freed": freed,
        "returned": returned,
        "esp": esp,
        "saved": saved,
        "above": above,
    }


MUTATIONS = (
    "prev_from_next_word", "skip_test_inverted", "held_from_previous",
    "complement_is_negative", "adjustment_on_complement", "adjustment_dropped",
    "adjustment_sign", "adjustment_from_node", "where_one_word_high",
    "first_store_dropped", "first_store_next", "second_store_dropped",
    "second_store_reread_early", "node_not_zeroed", "node_half_zeroed",
    "free_never", "free_test_dword", "free_line_word", "free_tag_sibling",
    "free_ecx_is_node", "returned_zero", "returned_prev", "esi_not_restored",
    "ebp_not_restored", "frame_not_popped", "ret_no_cleanup", "ret_extra_cleanup",
    "above_frame_written",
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