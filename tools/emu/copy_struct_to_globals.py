# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006be310 (copy_struct_to_globals) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python copy_struct_to_globals.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006be310

FUN_006be310 is a cdecl that takes one struct pointer and spreads its head into fixed
globals (measured 2026-12-05; XrefsTo found no static caller). It stores [p+0] at
DAT_0074c3e0, [p+0]-1 at DAT_0074c3e4, [p+4] at DAT_0074c3e8, [p+8] at DAT_0074c3ec and
[p+c] at DAT_00989c28. FUN_006bf760 later reads this block to size buffers (DAT_0074c3e0
acts as a count multiplied by 4). The oracle fills structs with distinct dwords and checks
every global against the mapping, both derived-minus-one included.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6BE310

MASK32 = 0xFFFFFFFF
PAD = 32


class CaseFailure(Exception):
    pass


def alloc_struct(machine, words):
    """A canary-padded block holding the four dwords; returns its pointer."""
    block = machine.alloc(16 + 2 * PAD)
    machine.mu.mem_write(block, b"\xcd" * (16 + 2 * PAD))
    p = block + PAD
    for i, w in enumerate(words):
        machine.w32(p + i * 4, w & MASK32)
    return p


def read_globals(machine):
    return {
        "0x74c3e0": machine.r32(0x74C3E0),
        "0x74c3e4": machine.r32(0x74C3E4),
        "0x74c3e8": machine.r32(0x74C3E8),
        "0x74c3ec": machine.r32(0x74C3EC),
        "0x989c28": machine.r32(0x989C28),
    }


def expected(words):
    """The mapping the model derives from the four struct dwords."""
    return {
        "0x74c3e0": words[0] & MASK32,
        "0x74c3e4": (words[0] - 1) & MASK32,
        "0x74c3e8": words[1] & MASK32,
        "0x74c3ec": words[2] & MASK32,
        "0x989c28": words[3] & MASK32,
    }


def check_case(machine, words):
    p = alloc_struct(machine, words)
    machine.call(ADDR, p & MASK32)
    got = read_globals(machine)
    want = expected(words)
    if got != want:
        raise CaseFailure(f"struct {words}: real {got}, model wants {want}")


def mutated_check(machine, p, words, mutant):
    """One bent expectation of the five globals; a note when the real call disagrees (mutant caught)."""
    machine.call(ADDR, p & MASK32)
    got = read_globals(machine)
    if mutant == "count_minus_one_dropped":            # +0x74c3e4 would hold [p+0], not [p+0]-1
        want = dict(expected(words)); want["0x74c3e4"] = words[0] & MASK32
    elif mutant == "fields_swapped_e8_ec":             # +0x74c3e8 and +0x74c3ec would trade sources
        want = dict(expected(words))
        want["0x74c3e8"], want["0x74c3ec"] = words[2] & MASK32, words[1] & MASK32
    elif mutant == "tail_source_shifted":              # +0x989c28 would come from [p+8], not [p+c]
        want = dict(expected(words)); want["0x989c28"] = words[2] & MASK32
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

    check_case(machine, [0x11223344, 0x55667788, 0x9abcdef0, 0x12345678])   # distinct dwords so every target is visible
    check_case(machine, [0, 0xFFFFFFFF, 1, 0x80000000])                     # the derived -1 wraps to 0 for a zero count
    rng = random.Random(args.seed)                                          # random structs over many counts
    for _ in range(args.count):
        check_case(machine, [rng.getrandbits(32) for _ in range(4)])
    print("all scenarios ok")

    if args.mutation_check:
        words = [0x11223344, 0x55667788, 0x9abcdef0, 0x12345678]             # distinct so each bend shows up
        p = alloc_struct(machine, words)
        cases = [
            ("count_minus_one_dropped", p),   # real e4 = count-1, bent wants count
            ("fields_swapped_e8_ec", p),      # real e8=words[1], ec=words[2]; bent swaps them
            ("tail_source_shifted", p),       # real 0x989c28=words[3]; bent wants words[2]
        ]
        for name, ptr in cases:
            note = mutated_check(machine, ptr, words, name)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()