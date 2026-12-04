# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a3120 (stored unit id alive check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stored_unit_alive.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a3120

FUN_004a3120 takes no arguments and leaves the result in AL only (the upper
bits of EAX stay untouched; RET with no cleanup). It reads the flag byte at
DAT_0x7c0260: zero means "no", anything nonzero proceeds. Then it calls
FUN_004639b0 (unit_find_table_b) with ECX = the dword stored in DAT_0x7c0261
and EDX = 1; a nonzero record makes AL 1, otherwise 0.

The same pair of globals belongs to a small module: FUN_004a3150 sets the flag
to 1 and stores each spawned critter's unit id in DAT_0x7c0261 after
d2d_critter_make. The only call site is FUN_004bde40 at 0x4bde50, which pairs
it with the sibling flag read FUN_004a3110 before spawning more critters.

The harness hooks unit_find_table_b with a per-case verdict and records its
arguments: when the flag byte is nonzero, exactly one call must happen with
ECX equal to the stored id and EDX 1; with the flag clear, no call may happen.
All 256 flag byte values run first; then draws use flag values that are 0, even-but-nonzero (2, 6) and odd, verdicts
0, -1, 2 and large positives, ids including -1, INT_MIN/INT_MAX extremes and
ordinary numbers. Mutants: ignore the flag byte, test only its low bit, treat
a result as true only when it equals exactly 1, invert the verdict; each must
fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4A3120

FIND_B = 0x4639B0               # unit_find_table_b: (ECX id, EDX type) -> record or 0
FLAG_G = 0x7C0260               # byte flag written by FUN_004a3150
ID_G = 0x7C0261                 # dword unit id written by FUN_004a3150


def model(flag, verdict, mutation):
    """Independent semantics; returns the predicted AL."""
    flag_set = flag & 0xFF != 0
    if mutation == "flag_ignored":                   # bug: never consults the flag byte
        flag_set = True
    if mutation == "flag_low_bit_only":              # bug: only bit 0 of the flag counts
        flag_set = bool(flag & 1)
    verdict_true = verdict != 0
    if mutation == "verdict_exactly_one":            # bug: only a result of exactly 1 counts
        verdict_true = verdict == 1
    if mutation == "verdict_inverted":               # bug: the opposite verdict wins
        verdict_true = not verdict_true
    return int(bool(flag_set and verdict_true))


MUTATIONS = ("flag_ignored", "flag_low_bit_only", "verdict_exactly_one", "verdict_inverted")


def run_case(machine, state, flag, id_bits, verdict, mutation):
    machine.mu.mem_write(FLAG_G, bytes([flag & 0xFF]))
    machine.w32(ID_G, id_bits)
    state["calls"] = []
    result = machine.call(ADDR, limit=2_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")

    problems = []
    want_calls = flag & 0xFF != 0 or mutation == "flag_ignored"
    calls = state["calls"]
    if len(calls) != (1 if want_calls else 0):
        problems.append(f"unit_find_table_b called {len(calls)} time(s), want {1 if want_calls else 0}")
    elif calls and calls[0] != (id_bits & 0xFFFFFFFF, 1):
        problems.append(f"find args ({calls[0][0]:#x}, {calls[0][1]:#x}) want ({id_bits:#x}, 0x1)")
    want = model(flag, verdict, mutation)
    got_al = result & 0xFF
    if got_al != want:
        problems.append(f"AL={got_al:#x} want {want:#x}")
    return problems


def draw_cases(rng, count):
    cases = []
    flags = (0, 2, 6, 4, 1, 0xFF, 0xFE, rng.randrange(256))
    verdicts = (0, -1 & 0xFFFFFFFF, 1, 2, 0x7FFFFFFF, rng.randrange(0, 4))
    ids = (-1, 0x7FFFFFFF, -0x80000000, 0, rng.randrange(1, 300), 0x1234)
    for flag in range(256):                         # every value of the flag byte first
        cases.append((flag, rng.choice(ids) & 0xFFFFFFFF, rng.choice(verdicts)))
    for _ in range(count):
        cases.append((rng.choice(flags), rng.choice(ids) & 0xFFFFFFFF, rng.choice(verdicts)))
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
    state = {"calls": []}
    verdict = [0]

    def find(e):
        state["calls"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return verdict[0] & 0xFFFFFFFF

    machine.hook(FIND_B, find, 0)                    # no stack args: (ECX id, EDX type) in registers

    saved_flag = machine.r32(FLAG_G) & 0xFF
    saved_id = machine.r32(ID_G)
    try:
        cases = [(f, i & 0xFFFFFFFF, v & 0xFFFFFFFF) for f, i, v in draw_cases(rng, args.count)]

        for number, case in enumerate(cases):
            verdict[0] = case[2]
            problems = run_case(machine, state, *case, None)
            if problems:
                raise SystemExit(f"case {number}: flag={case[0]:#x} id={case[1]:#x} verdict={case[2]:#x}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases of FUN_004a3120 (stored_unit_alive)")

        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = None
                for number, case in enumerate(cases):
                    verdict[0] = case[2]
                    problems = run_case(machine, state, *case, mutation)
                    if problems:
                        caught = (number, problems[0])
                        break
                if caught is None:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught {mutation}: case {caught[0]} {caught[1]}")
    finally:
        machine.mu.mem_write(FLAG_G, bytes([saved_flag]))
        machine.w32(ID_G, saved_id)


if __name__ == "__main__":
    main()