# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00475eb0 (cached_handles_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cached_handles_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00475eb0

FUN_00475eb0 is a plain no-arg function ending in RET with no return value
setup. It walks two cached handle globals, DAT_0x7b9554 then DAT_0x7b9558. For
each one: if the global is non-zero it calls FUN_00478a00 with the handle in
ECX (that function forwards to FUN_00601a50 and then runs a debug assert when
the pointer is non-null, so the oracle hooks it instead of executing it), then
stores zero into the global. A zero global is skipped without any call or
store, so after one run both globals are always zero.

The only reference found is the tail jump from FUN_00475ef0 at 0x475fbb (the
teardown half of the init pair that populates DAT_0x7b953c..0x7b9550); the two
globals themselves are written by FUN_00476bc0 and FUN_00476460.

Draws cover zero, one non-zero handle and two non-zero handles on both sides,
so the guard on each side, the call order 0x7b9554 before 0x7b9558 and the
clear-on-release behaviour of each slot are all exercised.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x475EB0
REL = 0x478A00                 # FUN_00478a00: release helper, hooked here
G_A = 0x7B9554
G_B = 0x7B9558


def model(a_in, b_in, mutation):
    """Expected release order; a zero slot is skipped by the real code."""
    frees = []
    if a_in != 0 or mutation == "always_release_a":   # bugs: drop one release / release when empty
        if mutation != "skip_release_a":
            frees.append(a_in)
    if b_in != 0 or mutation == "always_release_b":
        if mutation != "skip_release_b":
            frees.append(b_in)
    if mutation == "order_swapped" and len(frees) > 1:
        frees.reverse()                               # bug: release 0x7b9558 first
    return frees


def draw(rng):
    """Zero / one / two non-zero handles on the two slots."""
    pool = (0, 0, rng.randrange(0x10000, 0x70000000), rng.randrange(0x10000, 0x70000000))
    a = rng.choice(pool)
    b = rng.choice(pool)
    return a, b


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
    calls = []
    # FUN_00478a00 takes its handle in ECX with no stack arguments (nstack=0).
    machine.hook(REL, lambda e: (calls.append(e.mu.reg_read(U.UC_X86_REG_ECX)), 0)[1], 0)
    cases = [draw(rng) for _ in range(args.count)]

    def check_one(a_in, b_in, mutation):
        del calls[:]
        machine.w32(G_A, a_in & 0xFFFFFFFF)
        machine.w32(G_B, b_in & 0xFFFFFFFF)
        machine.call(ADDR, limit=2_000)
        want_frees = model(a_in & 0xFFFFFFFF, b_in & 0xFFFFFFFF, mutation)
        problems = []
        if calls != want_frees:
            problems.append(f"release order {[hex(v) for v in calls]} want {[hex(v) for v in want_frees]}")
        for label, addr in (("0x7b9554", G_A), ("0x7b9558", G_B)):
            after = machine.r32(addr) & 0xFFFFFFFF
            if after != 0:
                problems.append(f"{label}={after:#x} want 0 after release path")
        return problems

    for number, (a_in, b_in) in enumerate(cases):
        problems = check_one(a_in, b_in, None)
        if problems:
            raise SystemExit(f"case {number}: a={a_in:#x} b={b_in:#x}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00475eb0 (cached_handles_free)")

    if args.mutation_check:
        for mutation in ("skip_release_a", "skip_release_b", "order_swapped", "always_release_a"):
            caught = None
            for number, (a_in, b_in) in enumerate(cases):
                problems = check_one(a_in, b_in, mutation)
                if problems:
                    caught = (number, a_in, b_in, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: case {caught[0]} a={caught[1]:#x} b={caught[2]:#x} {caught[3]}")


if __name__ == "__main__":
    main()
