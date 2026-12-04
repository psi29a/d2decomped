# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00478160 (bar_wait_frames) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bar_wait_frames.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00478160

FUN_00478160 takes an ECX value and an EDX value (no stack arguments) and runs
eight frames. Per frame it first computes the loading-bar fill stored in
DAT_0x7bb3b4: when EDX*8 is zero that global becomes 0, otherwise it is the
signed quotient of ((ECX*8)<<8 + i*0x100) divided by EDX*8 at frame i. It then
calls FUN_004565e0 (the loading-screen draw that paints DAT_0x7bb3b4 wide) and
waits 250 ms through the kernel32 Sleep pointer stored in DAT_0x6cc258
(PUSH 0xfa, CALL [that slot]). The two callers are call sites inside
FUN_004781d0 at 0x478220 (both registers cleared) and 0x4782a5 (its chunk
counter and total), which runs on the join-transfer path cited in net-join.md.

The oracle hooks FUN_004565e0 to count frames and redirects DAT_0x6cc258 to a
recording stub so no real sleep or screen work happens; it checks the final
DAT_0x7bb3b4 value, the frame count and each recorded Sleep argument. Draws
cover EDX zero on both sides of the divide, negative ECX (the CDQ/sign path),
values around the 0x100 stride boundary and one large pair.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x478160
DRAW = 0x4565E0              # FUN_004565e0, the loading-screen draw
SLEEP_PTR_G = 0x6CC258       # DAT_0x6cc258: holds kernel32 Sleep at runtime
FAKE_SLEEP = 0x7F00FF00      # recording stub address for that pointer
FILL_G = 0x7BB3B4            # DAT_0x7bb3b4: the loading bar fill

MASK = 0xFFFFFFFF


def s32(value):
    value &= MASK
    return value - 0x100000000 if value >= 0x80000000 else value


def trunc_div(dividend, divisor):
    d, v = s32(dividend), s32(divisor)
    return d // v if (d < 0) == (v < 0) or d % v == 0 else -((-d) // v)


def model(ecx_in, edx_in, mutation):
    """(expected final fill, expected frames, expected sleep arg per frame)."""
    frames = 7 if mutation == "frames_seven" else 8
    w_raw = (edx_in * (32 if mutation == "divisor_4x" else 8)) & MASK
    base = ((ecx_in * 8) << 8) & MASK
    last = None
    for i in range(frames):
        dv = (base + i * 0x100) & MASK
        if w_raw == 0:
            last = base if mutation == "zero_path_stores_base" else 0
        else:
            last = trunc_div(dv, w_raw) & MASK
    return last, frames, (0xf3 if mutation == "sleep_arg_wrong" else 0xFA)


def draw_case(rng):
    ecx = rng.choice((-2, -1, 0, 1, 2, 5, 0x20, rng.randrange(-8, 9),
                      rng.randrange(0, 0x1000), rng.randrange(0, 0xFFFF)))
    edx = rng.choice((0, 0, 1, 2, 3, rng.randrange(0, 40), rng.randrange(0, 0xFFFF)))
    return ecx & MASK, edx & MASK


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
    draws, sleeps = [], []
    machine.hook(DRAW, lambda e: (draws.append(1), 0)[1], 0)
    machine.hook(FAKE_SLEEP, lambda e: (sleeps.append(e.arg(0)), 0)[1], 1)   # one dword arg (PUSH 0xfa)
    real_sleep_ptr = machine.r32(SLEEP_PTR_G)
    machine.w32(SLEEP_PTR_G, FAKE_SLEEP)
    cases = [draw_case(rng) for _ in range(args.count)]

    def check_one(ecx_in, edx_in, mutation):
        draws.clear()
        sleeps.clear()
        machine.w32(FILL_G, 0xDEADBEEF)
        machine.call(ADDR, ecx=ecx_in, edx=edx_in, limit=2_000_000)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")
        want_fill, frames, sleep_arg = model(ecx_in, edx_in, mutation)
        problems = []
        got_fill = machine.r32(FILL_G) & MASK
        if got_fill != (want_fill & MASK):
            problems.append(f"DAT_7bb3b4={got_fill:#x} want {want_fill:#x}")
        if len(draws) != frames:
            problems.append(f"frames={len(draws)} want {frames}")
        if sleeps and any(v != sleep_arg for v in sleeps):
            problems.append(f"sleep args {[hex(v) for v in sleeps]} want all {sleep_arg:#x}")
        elif len(sleeps) != frames:
            problems.append(f"sleep count={len(sleeps)} want {frames}")
        return problems

    try:
        for number, (ecx_in, edx_in) in enumerate(cases):
            problems = check_one(ecx_in, edx_in, None)
            if problems:
                raise SystemExit(f"case {number}: ECX={ecx_in:#x} EDX={edx_in:#x}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases of FUN_00478160 (bar_wait_frames)")

        if args.mutation_check:
            for mutation in ("divisor_4x", "zero_path_stores_base", "frames_seven", "sleep_arg_wrong"):
                caught = None
                for number, (ecx_in, edx_in) in enumerate(cases):
                    problems = check_one(ecx_in, edx_in, mutation)
                    if problems:
                        caught = (number, ecx_in, edx_in, problems[0])
                        break
                if caught is None:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught {mutation}: case {caught[0]} ECX={caught[1]:#x} EDX={caught[2]:#x} {caught[3]}")
    finally:
        machine.w32(SLEEP_PTR_G, real_sleep_ptr)


if __name__ == "__main__":
    main()
