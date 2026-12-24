#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004a7660: Split UTF-16 string at first LF (0x0a).

    cd tools/emu && .venv/bin/python wide_split_first_line.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a7660
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004A7660
FN_WIDE_LENGTH = 0x00526800
CALL_LIMIT = 20000

CLAIMS = (
    "no_zero_out_ptr",
    "no_nul_terminate_lf",
    "wrong_next_ptr_offset",
    "ignore_len_bound",
    "return_zero_on_split",
    "return_one_no_lf",
)


def model(units, fake_len, buf_addr, defect=None):
    out = list(units)
    next_ptr = 0xDEADBEEF if defect == "no_zero_out_ptr" else 0
    lf_idx = None
    for i, ch in enumerate(out):
        if ch == 0:
            break
        if ch == 0x000A:
            lf_idx = i
            break
    if lf_idx is None:
        ret = 1 if defect == "return_one_no_lf" else 0
        return (ret, next_ptr, tuple(out))
    if defect != "no_nul_terminate_lf":
        out[lf_idx] = 0
    in_bounds = (lf_idx < fake_len) or (defect == "ignore_len_bound")
    if not in_bounds:
        return (0, next_ptr, tuple(out))
    off = lf_idx * 2 if defect == "wrong_next_ptr_offset" else (lf_idx + 1) * 2
    next_ptr = (buf_addr + off) & 0xFFFFFFFF
    ret = 0 if defect == "return_zero_on_split" else 1
    return (ret, next_ptr, tuple(out))


def fixed_cases():
    return [
        ((0,), 0),
        ((0x41, 0x42, 0), 2),
        ((0x41, 0x0A, 0x42, 0), 3),
        ((0x0A, 0x41, 0), 2),
        ((0x41, 0x42, 0x0A, 0x43, 0), 2),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(0, 12)
        units = tuple(rng.choice([0x0A, 0x41, 0x42, 0x43, 0x20]) for _ in range(n)) + (0,)
        fake_len = rng.randint(0, n + 2)
        cases.append((units, fake_len))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4A7660)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    str_buf = machine.alloc(0x100)
    out_cell = machine.alloc(4)
    state = {"fake_len": 0}

    def on_wlen(_e):
        return state["fake_len"]

    machine.hook(FN_WIDE_LENGTH, on_wlen, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for units, fake_len in cases:
        state["fake_len"] = fake_len
        machine.w32(out_cell, 0xDEADBEEF)
        machine.mu.mem_write(str_buf, struct.pack(f"<{len(units)}H", *units))
        ret = machine.call(FUNC, ecx=str_buf, edx=out_cell, limit=CALL_LIMIT) & 0xFFFFFFFF
        out_units = struct.unpack(f"<{len(units)}H", machine.read(str_buf, len(units) * 2))
        actuals.append((ret, machine.r32(out_cell), out_units))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, str_buf)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, str_buf, defect=defect)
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
