# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c8020 (gdi_get_98a164) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gdi_get_98a164.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c8020

FUN_006c8020 is `MOV EAX,[0x98a164]; RET`: it returns the dword at 0x98a164
and nothing else. Its only caller in the image is FUN_006c8970 (GDI driver
slot +0xc8, 0x74c570), which passes the result as the second argument to
SelectObject.

The oracle sets the global to a known value, calls the function, and requires
the return value to match the model. `--mutation-check` plants one defect at a
time in the model and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C8020
GLOBAL = 0x98A164


def model(global_value, mutation):
    """The model for FUN_006c8020, with an optional planted defect.

    Returns the expected return value (EAX): the global's content, or the
    planted defect's value.
    """
    if mutation == "return_zero":
        return 0                            # bug: always returns 0
    elif mutation == "return_plus_one":
        return (global_value + 1) & 0xFFFFFFFF   # bug: returns global + 1
    else:
        return global_value


def fixed_cases():
    # Global values covering 0, small, and large values so each planted defect
    # is caught on a fixed case.
    return [0, 1, 0xDEADBEEF, 0xFFFFFFFF, 0x12345678]


def random_cases(rng, n):
    return [rng.getrandbits(32) for _ in range(n)]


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

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    def run_case(global_value):
        machine.w32(GLOBAL, global_value)
        return machine.call(ADDR, limit=100_000)

    for number, global_value in enumerate(cases):
        got = run_case(global_value)
        want = model(global_value, None)
        if got != want:
            raise SystemExit(
                f"case {number} global={global_value:#x} got={got:#x} want={want:#x}")
    print(f"ok: {len(cases)} cases of FUN_006c8020 (gdi_get_98a164)")
    if args.mutation_check:
        for mutation in ("return_zero", "return_plus_one"):
            first_bad = None
            for number, global_value in enumerate(cases):
                got = run_case(global_value)
                want = model(global_value, mutation)
                if got != want:
                    first_bad = (number, global_value, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, global_value, got, want = first_bad
            print(
                f"caught {mutation}: case {number} global={global_value:#x} "
                f"got={got:#x} want={want:#x}")


if __name__ == "__main__":
    main()
