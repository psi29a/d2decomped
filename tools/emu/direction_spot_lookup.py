# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dedb0 (direction spot record lookup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python direction_spot_lookup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dedb0

FUN_004dedb0 is a stdcall leaf of RET 0x8 with two stack arguments and an
index reached through the pointer in EAX. It reads the dword at [EAX], takes
that number as a direction, stores 0x6db9d8[direction] (the light-spot table
of lighting.md) into the first stack argument's target, and returns

    direction * 0x30 + base

with base 0x72a9e8 when the second stack argument is zero and 0x72abc8
otherwise ("while the wall is in front", tile bit 0 per lighting.md). The two
arrays are the startup-filled {x, y} subtile spot sets of directions 0..15.
The scanner and Ghidra XrefsTo find no callers at all: dead code.

The harness puts a direction in an allocated cell (the EAX argument), preloads
the store target with junk, runs both flag sides and the index range ends plus
random middles, then checks: the stored dword equals the table's value read
from the real global before the run, EAX's own cell is untouched, and the
returned address equals base + direction*0x30. The tables themselves are only
read here, restored at exit in case a future case writes them. Mutants: the
record stride 0x20 instead of 0x30, flag meaning inverted (any nonzero takes
the first array), and the store skipped; each must fail some case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4DEDB0

SPOT_TABLE_G = 0x6DB9D8         # direction -> dword (light-spot light index table)
BASE_A = 0x72A9E8               # flag zero: the "behind/side" array
BASE_B = 0x72ABC8               # any nonzero: the "in front" array
REC_STRIDE = 0x30

N_DIRS = 16


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def run_case(machine, direction_bits, flag_bits, junk_word=0xC7A5E3B1, mutation=None):
    cell = machine.alloc(16, zero=True)
    machine.w32(cell, direction_bits)
    target = machine.alloc(16, zero=False)
    machine.w32(target, junk_word)

    before_cell = bytes(machine.read(cell, 8))
    table_before = bytes(machine.read(SPOT_TABLE_G, N_DIRS * 4))   # the snapshot every expectation comes from
    want_store = struct.unpack_from("<I", table_before, (direction_bits & 0xFFFFFFFF) * 4)[0]
    result = machine.call(ADDR, target, flag_bits, regs={"EAX": cell}, limit=5_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")

    problems = []
    idx = direction_bits & 0xFFFFFFFF
    if idx >= N_DIRS:
        pass                                        # the real code would index past; only in-range draws run
    if bytes(machine.read(SPOT_TABLE_G, N_DIRS * 4)) != table_before:
        problems.append("the spot table was modified")
    base = (BASE_A if flag_bits == 0 else BASE_B) if mutation != "flag_inverted" \
        else (BASE_B if flag_bits == 0 else BASE_A)
    stride = REC_STRIDE if mutation != "stride_20" else 0x20

    got_store = machine.r32(target)
    if mutation == "skip_store":                    # bug: the target keeps its junk
        want_store = junk_word & 0xFFFFFFFF
    if got_store != (want_store & 0xFFFFFFFF):
        problems.append(f"stored {got_store:#x} want {want_store & 0xFFFFFFFF:#x}")

    want_ret = (base + idx * stride) & 0xFFFFFFFF
    if result & 0xFFFFFFFF != want_ret:
        problems.append(f"return {result & 0xFFFFFFFF:#x} want {want_ret:#x}")
    if bytes(machine.read(cell, 8)) != before_cell:
        problems.append("the EAX cell was modified")
    return problems


MUTATIONS = ("stride_20", "flag_inverted", "skip_store")


def draw_cases(rng, count):
    cases = []
    for _ in range(count):
        direction = rng.choice((0, 1, 15, rng.randrange(2, 16)))
        flag = rng.choice((0, 1, -1 & 0xFFFFFFFF, 2, rng.randrange(1 << 32)))
        junk = rng.randrange(0x100000000)
        cases.append((direction & 0xFFFFFFFF, flag, junk))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    saved_table = bytes(machine.read(SPOT_TABLE_G, N_DIRS * 4))
    try:
        cases = draw_cases(rng, args.count)

        for number, case in enumerate(cases):
            problems = run_case(machine, *case)
            if problems:
                raise SystemExit(f"case {number}: dir={case[0]} flag={case[1]:#x}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases of FUN_004dedb0 (direction_spot_lookup)")

        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = None
                for number, (direction, flag, junk) in enumerate(cases):
                    problems = run_case(machine, direction, flag, junk, mutation)
                    if problems:
                        caught = (number, problems[0])
                        break
                if caught is None:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught {mutation}: case {caught[0]} {caught[1]}")
    finally:
        machine.mu.mem_write(SPOT_TABLE_G, saved_table)      # the table stays read-only for the game


if __name__ == "__main__":
    main()