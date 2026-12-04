# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00483ae0 (in_rect_7bcb1c) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python in_rect_7bcb1c.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00483ae0

FUN_00483ae0 is a fastcall predicate with no memory writes: it returns 1 only
when EAX lies strictly between the signed dwords at 0x7bcb1c and 0x7bcb20 AND
ECX lies inclusively between the signed dwords at 0x7bcb24 and 0x7bcb28, else 0.
Only caller is FUN_004873a0 at 0x48750a. The four globals are written per case
so each comparison edge (equal, one below, one above) gets drawn.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x483AE0
LO_A, HI_A = 0x7BCB1C, 0x7BCB20          # the EAX bounds (strict)
LO_B, HI_B = 0x7BCB24, 0x7BCB28          # the ECX bounds (inclusive)


def model(lo_a, hi_a, lo_b, hi_b, eax_in, ecx_in, mutation):
    """The expected return value for FUN_00483ae0."""
    in_range_a = lo_a < eax_in < hi_a if mutation != "strictness_flipped" else lo_a <= eax_in <= hi_a
    if mutation == "a_gate_dropped":
        in_range_a = True
    in_range_b = (lo_b <= ecx_in <= hi_b) if mutation != "b_strictness_flipped" else (lo_b < ecx_in < hi_b)
    return 1 if in_range_a and in_range_b else 0


def draw(rng):
    """One case; bounds straddle zero and draws land on each edge."""
    lo_a = rng.randrange(-64, 0)
    hi_a = lo_a + rng.randrange(1, 96)
    lo_b = rng.randrange(-64, 0)
    hi_b = lo_b + rng.randrange(1, 96)
    eax_in = rng.choice((lo_a, lo_a + 1, hi_a - 1, hi_a, hi_a + 1, (lo_a + hi_a) // 2))
    ecx_in = rng.choice((lo_b, lo_b + 1, hi_b - 1, hi_b, hi_b + 1, (lo_b + hi_b) // 2))
    return lo_a, hi_a, lo_b, hi_b, eax_in, ecx_in


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    cases = [draw(rng) for _ in range(args.count)]

    def check_one(lo_a, hi_a, lo_b, hi_b, eax_in, ecx_in, mutation):
        # The globals live in the image's .data; set them per case.
        machine.w32(LO_A, lo_a)                        # w32 masks to u32; the callee reads it signed
        machine.w32(HI_A, hi_a)
        machine.w32(LO_B, lo_b)
        machine.w32(HI_B, hi_b)
        got = machine.call(ADDR, ecx=ecx_in, regs={"EAX": eax_in}, limit=10_000) & 0xFFFFFFFF
        want = model(lo_a, hi_a, lo_b, hi_b, eax_in, ecx_in, mutation)
        problems = []
        if got != want:
            problems.append(f"return={got} want={want}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: {case}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00483ae0 (in_rect_7bcb1c)")

    if args.mutation_check:
        for mutation in ("strictness_flipped", "a_gate_dropped", "b_strictness_flipped"):
            caught = None
            for number, case in enumerate(cases):
                problems = check_one(*case, mutation)
                if problems:
                    caught = (number, case, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, case, problem = caught
            print(f"caught {mutation}: case {number} {case} {problem}")


if __name__ == "__main__":
    main()