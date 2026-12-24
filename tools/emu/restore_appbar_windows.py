#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004f5f60: Restore up to 4 saved appbar windows via ShowWindow unless DAT_007c8cb4 == 1.

    cd tools/emu && .venv/bin/python restore_appbar_windows.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f5f60
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F5F60
DAT_SKIP_FLAG = 0x007C8CB4
IAT_SHOW_WINDOW = 0x006CC4EC
TABLE_BASE = 0x007C9278
STRIDE = 0x30
NUM_ENTRIES = 4
CALL_LIMIT = 20000

CLAIMS = (
    "skip_guard_check",
    "invert_guard",
    "wrong_stride",
    "only_three_entries",
    "swap_args",
    "wrong_cmd_offset",
)


def model(flag, entries, defect=None):
    if defect == "invert_guard":
        if flag != 1:
            return ()
    elif defect != "skip_guard_check":
        if flag == 1:
            return ()

    count = 3 if defect == "only_three_entries" else NUM_ENTRIES
    out = []
    for i in range(count):
        hwnd, alt_cmd, cmd = entries[i]
        if defect == "wrong_stride" and i > 0:
            hwnd = 0
        if hwnd != 0:
            c = alt_cmd if defect == "wrong_cmd_offset" else cmd
            if defect == "swap_args":
                out.append((c & 0xFFFFFFFF, hwnd & 0xFFFFFFFF))
            else:
                out.append((hwnd & 0xFFFFFFFF, c & 0xFFFFFFFF))
    return tuple(out)


def fixed_cases():
    return [
        (1, ((0x10, 1, 5), (0x20, 2, 6), (0x30, 3, 7), (0x40, 4, 8))),
        (0, ((0x10, 1, 5), (0, 2, 6), (0x30, 3, 7), (0x40, 4, 8))),
        (2, ((0, 1, 5), (0, 2, 6), (0, 3, 7), (0x99, 4, 1))),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        flag = rng.choice((0, 1, 2, rng.getrandbits(32)))
        entries = tuple(
            (
                0 if rng.choice((True, False, False)) else rng.getrandbits(32),
                rng.getrandbits(32),
                rng.getrandbits(32),
            )
            for _ in range(NUM_ENTRIES)
        )
        cases.append((flag, entries))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4F5F60)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"calls": []}

    def h_show_window(e):
        state["calls"].append((e.arg(0), e.arg(1)))
        return (1, 2)

    iat_slot = machine.r32(IAT_SHOW_WINDOW)
    machine.slots[iat_slot] = ("ShowWindow", h_show_window)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for flag, entries in cases:
        machine.w32(DAT_SKIP_FLAG, flag)
        for i, (hwnd, alt_cmd, cmd) in enumerate(entries):
            base = TABLE_BASE + i * STRIDE
            machine.mu.mem_write(base, b"\x00" * STRIDE)
            machine.w32(base + 0x00, hwnd)
            machine.w32(base + 0x08, alt_cmd)
            machine.w32(base + 0x0C, cmd)
        state["calls"].clear()
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append(tuple(state["calls"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
