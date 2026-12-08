# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045bd40 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slist_destroy_copy.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045bd40

0x45bd40..0x45bd7b (60 bytes, 22 instructions), disassembled 2026-12-05:

    PUSH ESI; MOV ESI,ECX; CALL 0x45bd00; LEA EAX,[ESI+0x4]; MOV ESI,[EAX]
    TEST ESI,ESI; JZ done; MOV EDX,[EAX+0x4]; TEST EDX,EDX; JGE adjust
    NOT EDX; JMP link
    adjust: MOV ECX,EAX; SUB ECX,[ESI+0x4]; ADD EDX,ECX
    link: MOV [EDX],ESI; MOV ECX,[EAX]; MOV EDX,[EAX+0x4]
    MOV [ECX+0x4],EDX; MOV [EAX],0x0; MOV [EAX+0x4],0x0
    done: POP ESI; RET

Those 22 instructions are the body of `slist_destroy` (FUN_00420790,
source-list.md) with each jump target taken relative to this function's own
start, and its callee 0x45bd00 (0x45bd00..0x45bd3c, 61 bytes) is the body of
`slist_clear` (FUN_00420750) the same way.

`ECX` is the list and nothing else: no stack argument is read, and the body ends
on a plain `RET` after `POP ESI`, so the frame is the one `PUSH ESI` made and
the path pops no argument word. 0x45bd00 runs first, entered with that same
`ECX`; the word it answers in EAX is overwritten by the `LEA` that follows, so
nothing of that answer can be observed. The pair at `ECX+4` is then the link of
the `slist_unlink` body (`source-list.md`): the write address is the link's `+4`
plus the link minus its previous link's `+4` when that `+4` is not negative, and
the complement of it when it is; the previous link takes the link at that
address, the previous link's `+4` takes the link's `+4` as stored afterwards, and
the link becomes 0, 0. Nothing happens when the link's `+0` is 0. EAX holds the
link address (`ECX+4`) at the `RET`, so the function returns it.

Watched memory is the 512-byte arena of the case, the two scratch pages at 0 and over
0x7ffff000 (the pages the negative arm's boundary values complement to) and
the 0x40 bytes above the entry ESP, which the body must leave alone. The only
register the body keeps is ESI (`PUSH ESI` / `POP ESI`), so the incoming ESI is
an observable too. Every case runs game.exe's own code with 0x45bd00 hooked to a
handler that records the ECX it is entered with and answers a fresh word; the
whole arena image is compared against the model's, which checks the writes and
the dwords the function must leave alone. `--mutation-check` plants one defect
at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_ESI,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45BD40
NAME = "slist_destroy_3"
CLEAR = 0x45BD00          # the callee: a copy of slist_clear, hooked here
M32 = 0xFFFFFFFF
ARENA = 512
OFF_STRUCT = 16                 # ECX: the list, whose link sits at +4
OFF_NODE = 64                  # the link's previous link
OFF_TARGET = 192               # where the first write is expected to land
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4        # emu.call pushes RET_MAGIC and no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4               # POP ESI, then a plain RET
SENTINEL = 0x5A5A5A5A
SCRATCH = ((0x0, 0x1000), (0x7FFFF000, 0x2000))    # what 0xffffffff and 0x80000000 complement to
SCRATCH_BLANK = tuple(struct.pack("<%dI" % (size // 4), *([SENTINEL] * (size // 4)))
                      for _, size in SCRATCH)
SAVED_ESI = 0x22222222                      # the incoming ESI
PREV_WORD = 0x33333333                      # the previous link's +0, unread here
WORDS = ARENA // 4
BLANK = struct.pack("<%dI" % WORDS, *([SENTINEL] * WORDS))
COMPLEMENT = None            # the case asks for a link +4 whose complement is the target
TARGETS = (OFF_TARGET, OFF_TARGET + 4, OFF_NODE, OFF_NODE + 4,
           OFF_STRUCT, OFF_STRUCT + 4, OFF_STRUCT + 8)
ARENA_BASE = [0]              # the rig's arena, set before the model runs


class Rig:
    """One emulator with the arena, the two scratch pages and the hooked callee."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.arena = self.machine.alloc(ARENA)
        self.machine.mu.mem_map(SCRATCH[0][0], SCRATCH[0][1], UC_PROT_ALL)
        self.machine.mu.mem_map(SCRATCH[1][0], SCRATCH[1][1], UC_PROT_ALL)
        self.drained = ()
        self.answers = random.Random(0)
        self.machine.hook(CLEAR, self.on_clear, 0)     # 0x45bd00 ends on a plain RET

    def on_clear(self, e):
        """0x45bd00: records the ECX it is entered with and answers a fresh word.
        FUN_0045bd40 overwrites EAX with the LEA, so the answer is not observable;
        the call itself is."""
        self.drained += (e.mu.reg_read(UC_X86_REG_ECX),)
        return self.answers.getrandbits(32)

    def run(self, case, seed):
        """Call the traced function; return what it did and left behind."""
        image, struct_addr, _, _ = layout(self.arena, case)
        machine = self.machine
        machine.mu.mem_write(self.arena, bytes(image))
        for (base, _size), blank in zip(SCRATCH, SCRATCH_BLANK, strict=True):
            machine.mu.mem_write(base, blank)
        for offset in range(0, 0x40, 4):           # the words above the entry ESP
            machine.w32(SP_INIT + offset, SENTINEL)
        self.drained = ()
        self.answers = random.Random(seed)
        machine.call(FUNC, ecx=struct_addr, limit=CALL_LIMIT,
                     regs=dict(esi=SAVED_ESI))
        return {
            "image": bytes(machine.read(self.arena, ARENA)),
            "scratch": tuple(machine.read(base, size) for base, size in SCRATCH),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "drained": self.drained,
            "above": tuple(machine.r32(SP_INIT + offset) for offset in range(0, 0x40, 4)),
        }


def layout(base, case):
    """The arena the case sets up: a blank arena, the list's link pair, the
    previous link and its `+4`, the word that makes the write land where the case
    asks. Shared by the rig and the model as the description of the input."""
    zero_link, raw, target_off, delta = case
    struct_addr = base + OFF_STRUCT
    prev = base + OFF_NODE
    where = base + target_off + delta
    link_word = 0 if zero_link else prev
    stored = ((~where) & M32) if raw is COMPLEMENT else raw
    image = bytearray(BLANK)
    put(image, struct_addr + 4, link_word)
    put(image, struct_addr + 8, stored)
    if link_word:
        put(image, prev, PREV_WORD)
        # on the non-negative arm the adjustment moves the write onto the target
        put(image, prev + 4,
            SENTINEL if stored >= 0x80000000 else (stored + struct_addr + 4 - where) & M32)
    return image, struct_addr, prev, where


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
    """(the link's `+0` is 0, the link's `+4`, the target's offset in the arena,
    the extra shift). The three tests are walked from both sides: a link `+0` of
    0 against a non-zero one, and a `+4` of 0, 1 or 0x7fffffff (the adjustment
    arm, its largest value) against 0x80000000 or 0xffffffff (the complement arm,
    its smallest and its largest) or the complement of a target inside the arena.
    The targets also name the link's own two words and the previous link, so the
    words the body reads again after its first store are exercised."""
    cases = []
    for zero_link in (0, 1):
        for raw in (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, COMPLEMENT):
            for target in TARGETS:
                for delta in (0, 4):
                    cases.append((zero_link, raw, target, delta))
    return cases


def random_case(rng):
    """A link that is there four cases out of five, and the write address on the
    adjustment arm, on the complement arm or in one of the two scratch pages."""
    zero_link = 0 if rng.getrandbits(4) else 1
    arm = rng.choice(("adjust", "adjust", "complement", "high", "low"))
    if arm == "adjust":
        raw = rng.getrandbits(31)
    elif arm == "complement":
        raw = COMPLEMENT
    elif arm == "high":
        raw = (~rng.randrange(SCRATCH[1][0], SCRATCH[1][0] + SCRATCH[1][1] - 4)) & M32
    else:
        raw = (~rng.randrange(SCRATCH[0][0], SCRATCH[0][0] + SCRATCH[0][1] - 4)) & M32
    return (zero_link, raw, rng.choice(TARGETS), rng.choice((0, 4)))


def model(case, mutation=None):
    """What the traced function should do, from the disassembly only. Writes that
    a defect sends outside the arena are dropped, so the image shows the
    difference."""
    image, struct_addr, _, _ = layout(ARENA_BASE[0], case)
    pages = [(base, size, bytearray(blank))
             for (base, size), blank in zip(SCRATCH, SCRATCH_BLANK, strict=True)]
    link = struct_addr + 4
    if mutation == "link_is_struct":
        link = struct_addr                        # bug: the LEA [ESI+0x4] dropped
    drained = (struct_addr,)
    if mutation == "drain_not_called":
        drained = ()                              # bug: the CALL 0x45bd00 skipped
    elif mutation == "drain_called_twice":
        drained = (struct_addr, struct_addr)      # bug: one call too many
    elif mutation == "drain_arg_is_link":
        drained = (link,)                         # bug: ECX advanced before the CALL
    first = get(image, link)
    worked = bool(first)
    if mutation == "zero_link_worked":
        first, worked = 1, True                   # bug: the zero link not skipped
    if worked:
        held = get(image, link + 4)
        if mutation == "held_from_previous":
            held = get(image, first + 4)          # bug: the wrong word read
        if held >= 0x80000000:
            where = ~held & M32
            if mutation == "complement_is_negative":
                where = (-held) & M32             # bug: NEG where the body has NOT
            elif mutation == "adjustment_on_complement":
                where = (where + link - get(image, first + 4)) & M32
        else:
            base = get(image, first + 4)
            where = (held + link - base) & M32
            if mutation == "adjustment_dropped":
                where = held                      # bug: the SUB / ADD pair skipped
            elif mutation == "adjustment_sign":
                where = (held - link + base) & M32
            elif mutation == "adjustment_from_previous":
                where = (held + link - first) & M32       # bug: the previous link itself
        if mutation == "where_one_word_high":
            where += 4                            # bug: one dword past the target
        if mutation == "first_store_dropped":
            pass                                  # bug: MOV [EDX],ESI skipped
        elif mutation == "first_store_held_word":
            store(where, get(image, first), image, pages)   # bug: the previous link's +0
        else:
            store(where, first, image, pages)   # MOV [EDX],ESI
        # the link's two words are read again after that store
        early = mutation == "second_store_reread_early"
        again_link = first if early else get(image, link)
        again_held = held if early else get(image, link + 4)
        if mutation != "second_store_dropped":
            store(again_link + 4, again_held, image, pages)
        if mutation == "link_not_zeroed":
            pass                                  # bug: the two zero stores skipped
        elif mutation == "link_half_zeroed":
            store(link, 0, image, pages)        # bug: only MOV [EAX],0
        else:
            store(link, 0, image, pages)        # MOV [EAX],0
            store(link + 4, 0, image, pages)    # MOV [EAX+4],0
    returned = link
    if mutation == "returned_zero":
        returned = 0                              # bug: EAX cleared before the ret
    elif mutation == "returned_struct":
        returned = struct_addr                    # bug: ECX instead of the link
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                           # bug: the POP ESI dropped
    elif mutation == "ret_pops_argument":
        esp = ESP_AFTER_RET + 4                   # bug: an argument word popped
    esi = SAVED_ESI
    if mutation == "esi_not_restored":
        esi = first if worked else 0              # bug: the PUSH / POP ESI pair dropped
    above = (SENTINEL,) * 16
    if mutation == "above_frame_written":
        above = (SENTINEL,) * 15 + (link,)        # bug: a word above the entry ESP
    return {
        "image": bytes(image),
        "scratch": tuple(bytes(page) for _, _, page in pages),
        "returned": returned,
        "esp": esp,
        "esi": esi,
        "drained": drained,
        "above": above,
    }


MUTATIONS = (
    "link_is_struct", "drain_not_called", "drain_called_twice", "drain_arg_is_link",
    "zero_link_worked", "held_from_previous", "complement_is_negative",
    "adjustment_on_complement", "adjustment_dropped", "adjustment_sign",
    "adjustment_from_previous", "where_one_word_high", "first_store_dropped",
    "first_store_held_word", "second_store_dropped", "second_store_reread_early",
    "link_not_zeroed", "link_half_zeroed", "returned_zero", "returned_struct",
    "esi_not_restored", "frame_not_popped", "ret_pops_argument",
    "above_frame_written",
)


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
        for key in ("image", "scratch", "returned", "esp", "esi", "drained", "above"):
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