# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00415140 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python store_four_dwords.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00415140

`FUN_00415140` (`0x415140..0x41515d`, 13 instructions) takes the destination in
`ECX` and four stack words, and `ret 0x10`:

    EDX = [EBP+0xc]; EAX = ECX; ECX = [EBP+8];  [EAX]     = ECX   (word 1)
    ECX = [EBP+0x10];               [EAX+0x4]   = EDX     (word 2)
    EDX = [EBP+0x14];               [EAX+0x8]   = ECX     (word 3)
                                    [EAX+0xc]   = EDX     (word 4)
    POP EBP; RET 0x10

The register dance loads word 2 first, so the instruction order is not the
store order: `word i` (`[EBP+8+4i]`) lands at `[ECX+4i]`.  `EAX` keeps the
incoming `ECX` for the whole body, so the value in `EAX` at the `ret` is the
destination pointer, and `ECX` at the `ret` is word 3 — the last value that
register took.  There is no branch, no null test on `ECX` and no callee.

The observables of a case are the four dwords the destination now holds, three
sentinels (the 16 bytes right after the destination, 16 further bytes of the
same block, and a second heap block), the four stack words the frame read, the
returned `EAX`, `ECX` at the `ret`, `EIP == emu.RET_MAGIC` and the `ESP` the
`ret 0x10` leaves.  A case runs with all four words equal and with each of the
boundary values `0`, `1`, `0x7fffffff`, `0x80000000` and `0xffffffff` in one
position at a time, so a wrong order or a dropped store shows up.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x415140
WORDS = 4
WORD_SIZE = 4
CLEANUP = 0x10              # RET 0x10 at 0x41515d
BLOCK = 48                  # destination (16), guard (16), spare (16)
GUARD = 16
MASK = 0xFFFFFFFF
BOUNDARY = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (WORDS + 1)     # four stack words plus the return address
KEYS = ("dest", "guard", "spare", "other", "stack", "returned", "ecx", "esp")


class Rig:
    """One emulator; each case fills the destination block with a fresh pattern
    and re-rolls the four words the frame reads."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)

    def pattern(self, length):
        return bytes((i * 7 + self.rng.randrange(256)) & 0xFF for i in range(length))

    def run(self, words):
        """Call FUN_00415140 with ECX the destination and `words` on the stack."""
        machine = self.machine
        block = machine.alloc(BLOCK)
        before = self.pattern(BLOCK)
        machine.mu.mem_write(block, before)
        other = machine.alloc(BLOCK)
        other_before = self.pattern(BLOCK)
        machine.mu.mem_write(other, other_before)
        for slot, word in enumerate(words):
            machine.w32(ENTRY_ESP + 4 + WORD_SIZE * slot, word)
        machine.call(FUNC, *words, ecx=block, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "dest": tuple(machine.r32(block + WORD_SIZE * i) for i in range(WORDS)),
            "guard": (machine.read(block + WORDS * WORD_SIZE, GUARD)
                      == before[WORDS * WORD_SIZE:WORDS * WORD_SIZE + GUARD]),
            "spare": machine.read(block + 2 * GUARD, GUARD) == before[2 * GUARD:],
            "other": machine.read(other, BLOCK) == other_before,
            "stack": tuple(machine.r32(ENTRY_ESP + 4 + WORD_SIZE * i) for i in range(WORDS)),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "block": block,
            "before": before,
        }


def fixed_cases():
    """(w1, w2, w3, w4): all four words equal, and each boundary value in one
    position at a time, the other three positions holding a fixed pattern."""
    cases = [(value,) * WORDS for value in BOUNDARY]
    cases.append((0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 1))   # the extremes, one per slot
    for slot in range(WORDS):
        for value in BOUNDARY:
            words = [0x11111111, 0x22222222, 0x33333333, 0x44444444]
            words[slot] = value
            cases.append(tuple(words))
    cases.append((0x11111111, 0x11111111, 0x22222222, 0x22222222))
    cases.append((0xFFFFFFFF, 0, 1, 0x80000000))
    return cases


def random_case(rng):
    return tuple(rng.getrandbits(32) if rng.random() < 0.7 else rng.choice(BOUNDARY)
                 for _ in range(WORDS))


def model(case, got, mutation=None):
    """What FUN_00415140 should do, from the disassembly only.  The expected
    destination words come from the inputs; `got` supplies only the values the
    function is expected to leave alone."""
    words = tuple(case)
    block = got["block"]
    before = got["before"]
    initial = tuple(int.from_bytes(before[WORD_SIZE * i:WORD_SIZE * (i + 1)], "little")
                    for i in range(WORDS))
    dest = list(words)
    if mutation == "swap_first_two":                       # bug: reads the load order
        dest[0], dest[1] = words[1], words[0]
    elif mutation == "swap_last_two":
        dest[2], dest[3] = words[3], words[2]
    elif mutation == "second_word_is_first":
        dest[1] = words[0]                                 # bug: the ECX reload skipped
    elif mutation == "fourth_word_is_third":
        dest[3] = words[2]
    elif mutation == "dest_offset_plus_four":              # bug: the wrong base offset
        dest = [initial[0], *words[:WORDS - 1]]            # bug: the block starts one word late
    elif mutation == "last_store_dropped":
        dest[3] = initial[3]
    elif mutation == "first_store_dropped":
        dest[0] = initial[0]
    elif mutation == "no_stores":
        dest = list(initial)
    result = {
        "dest": tuple(dest),
        "guard": True,
        "spare": True,
        "other": True,
        "stack": words,
        "returned": block,
        "ecx": words[2],
        "esp": ENTRY_ESP + 4 + CLEANUP,
    }
    if mutation == "writes_guard":                         # bug: claims the 5th dword went out
        result["guard"] = False
    elif mutation == "writes_spare":
        result["spare"] = False
    elif mutation == "writes_other":
        result["other"] = False
    elif mutation == "writes_stack":                       # bug: claims the frame wrote back
        result["stack"] = (0, 0, 0, 0)
    elif mutation == "return_zero":
        result["returned"] = 0
    elif mutation == "returns_first_word":
        result["returned"] = words[0]
    elif mutation == "ecx_is_dest":                       # bug: ECX keeps the destination
        result["ecx"] = block
    elif mutation == "ecx_is_first_word":
        result["ecx"] = words[0]
    elif mutation == "cleanup_0xc":
        result["esp"] = ENTRY_ESP + 4 + 0xC
    elif mutation == "cleanup_0x14":
        result["esp"] = ENTRY_ESP + 4 + 0x14
    elif mutation == "frame_not_popped":
        result["esp"] = ENTRY_ESP
    return result


MUTATIONS = (
    "swap_first_two", "swap_last_two", "second_word_is_first", "fourth_word_is_third",
    "dest_offset_plus_four", "last_store_dropped", "first_store_dropped", "no_stores",
    "writes_guard", "writes_spare", "writes_other", "writes_stack", "return_zero",
    "returns_first_word", "ecx_is_dest", "ecx_is_first_word", "cleanup_0xc",
    "cleanup_0x14", "frame_not_popped",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (store_four_dwords)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
