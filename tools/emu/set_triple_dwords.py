# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006bc290 (set_triple_dwords) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python set_triple_dwords.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bc290

FUN_006bc290 is a cdecl setter that stores three dwords on an object (measured 2026-12-05).
Given an object pointer it writes the first argument to +0x118, the second to +0x11c and
the third to +0x120, but only when the object pointer is nonzero; a null object is skipped.
XrefsTo found no static caller (offsets sit in the Battle.net / slot-pool code neighbourhood:
slot_pool_reset reads +0x108 and +0x118). The oracle fills a canary object, checks the three
fields land while their neighbours stay untouched, and that a null object writes nothing.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6BC290

MASK32 = 0xFFFFFFFF
PAD = 32
CANARY = 0xCDCDCDCD          # every un-written dword in the object reads back as this
OFF_A, OFF_B, OFF_C = 0x118, 0x11C, 0x120


class CaseFailure(Exception):
    pass


def alloc_obj(machine):
    """A canary-filled block; the object pointer lands PAD in so +0x124 stays inside."""
    block = machine.alloc(0x200)
    machine.mu.mem_write(block, b"\xcd" * 0x200)
    return block + PAD


def set_fields(machine, obj, v2, v3, v4):
    machine.call(ADDR, obj & MASK32, v2 & MASK32, v3 & MASK32, v4 & MASK32)


def check_case(machine, obj, v2, v3, v4):
    """A nonzero object receives all three dwords; a null one writes nothing."""
    set_fields(machine, obj, v2, v3, v4)
    if obj == 0:
        return                                       # the guard skipped every write; nothing to read back
    got = {OFF_A: machine.r32(obj + OFF_A), OFF_B: machine.r32(obj + OFF_B), OFF_C: machine.r32(obj + OFF_C)}
    want = {OFF_A: v2 & MASK32, OFF_B: v3 & MASK32, OFF_C: v4 & MASK32}
    if got != want:
        raise CaseFailure(f"obj {obj:#x}: real {got}, model wants {want}")
    for nb in (OFF_A - 4, OFF_C + 4):                # the dwords around the triple stay as the canary left them
        if machine.r32(obj + nb) & MASK32 != CANARY:
            raise CaseFailure(f"obj {obj:#x}: neighbour +{nb:x} clobbered")


def mutated_check(machine, obj, v2, v3, v4, mutant):
    """One bent expectation of the three fields; a note when the real call disagrees (mutant caught)."""
    set_fields(machine, obj, v2, v3, v4)
    got = {OFF_A: machine.r32(obj + OFF_A), OFF_B: machine.r32(obj + OFF_B), OFF_C: machine.r32(obj + OFF_C)}
    if mutant == "swap_first_two":                    # the first two dwords would trade places
        want = {OFF_A: v3 & MASK32, OFF_B: v2 & MASK32, OFF_C: v4 & MASK32}
    elif mutant == "third_field_skipped":             # only +0x118/+0x11c written; +0x120 left as canary
        want = {OFF_A: v2 & MASK32, OFF_B: v3 & MASK32, OFF_C: CANARY}
    elif mutant == "fields_shifted_plus_four":        # the triple would land 4 bytes later (+0x11c/+0x120/+0x124)
        want = {OFF_A: CANARY, OFF_B: v2 & MASK32, OFF_C: v3 & MASK32}
    else:
        raise ValueError(mutant)
    if got != want:
        return f"real {got}, bent wants {want}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))

    obj = alloc_obj(machine)
    check_case(machine, obj, 0x11223344, 0x55667788, 0x9abcdef0)   # all three fields land on a fresh canary object
    set_fields(machine, obj, 0xAAAABBBB, 0xCCCCDDDD, 0x12345678)   # a second call overwrites the same three dwords
    check_case(machine, obj, 0xAAAABBBB, 0xCCCCDDDD, 0x12345678)
    check_case(machine, 0, 0x11111111, 0x22222222, 0x33333333)     # null object: the guard skips every write

    rng = random.Random(args.seed)                    # fresh objects and random field values
    for _ in range(args.count):
        o = alloc_obj(machine)
        check_case(machine, o, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
    print("all scenarios ok")

    if args.mutation_check:
        v2, v3, v4 = 0x11223344, 0x55667788, 0x9abcdef0   # distinct so swap/shift are visible
        cases = [                                          # each mutant needs fields its bend changes
            ("swap_first_two", v2, v3, v4),                # real +0x118=v2, bent wants v3
            ("third_field_skipped", v2, v3, v4),           # real +0x120=v4, bent wants canary
            ("fields_shifted_plus_four", v2, v3, v4),      # real +0x118=v2, bent wants canary there
        ]
        for name, a, b, c in cases:
            o = alloc_obj(machine)                          # a fresh canary object per mutant run
            note = mutated_check(machine, o, a, b, c, name)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()