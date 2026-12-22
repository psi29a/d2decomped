#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00401640: Format 'Main Thread' into out_buf when tid == DAT_00992b1c, else empty string, return AL=1.

    cd tools/emu && .venv/bin/python crash_thread_name_lookup.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00401640
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00401640
STRCPY_SAFE = 0x006859D2
DAT_MAIN_TID = 0x00992B1C
STR_MAIN_THREAD = 0x006FF988
BUF_SIZE = 0x80
CALL_LIMIT = 20000

CLAIMS = (
    "invert_id_match",
    "wrong_buf_size",
    "wrong_src_str",
    "wrong_count_arg",
    "skip_empty_nul",
    "return_zero",
)


def model(main_tid, tid, init_b0, init_b1, out_buf, defect=None):
    matched = (main_tid != tid) if defect == "invert_id_match" else (main_tid == tid)
    ret = 0 if defect == "return_zero" else 1
    if matched:
        sz = 0x40 if defect == "wrong_buf_size" else BUF_SIZE
        src = STR_MAIN_THREAD + 1 if defect == "wrong_src_str" else STR_MAIN_THREAD
        cnt = 0 if defect == "wrong_count_arg" else 0xFFFFFFFF
        return (ret, (out_buf, sz, src, cnt), init_b0 & 0xFF, init_b1 & 0xFF)
    b0 = (init_b0 & 0xFF) if defect == "skip_empty_nul" else 0
    return (ret, None, b0, init_b1 & 0xFF)


def fixed_cases():
    return [
        (0x1234, 0x1234, 0x41, 0x42),
        (0x1234, 0x5678, 0x41, 0x42),
        (0, 0, 0xFF, 0xEE),
        (0, 1, 0xFF, 0xEE),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        main_tid = rng.getrandbits(32)
        tid = main_tid if rng.choice((True, False)) else rng.getrandbits(32)
        cases.append((main_tid, tid, rng.randint(1, 255), rng.randint(0, 255)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x401640)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    out_buf = machine.alloc(0x100)
    state = {"call": None}

    def h_strcpy(e):
        state["call"] = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        return 0

    machine.hook(STRCPY_SAFE, h_strcpy, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for main_tid, tid, init_b0, init_b1 in cases:
        machine.w32(DAT_MAIN_TID, main_tid)
        machine.mu.mem_write(out_buf, bytes([init_b0, init_b1]))
        state["call"] = None
        eax = machine.call(FUNC, tid, regs={"eax": out_buf}, limit=CALL_LIMIT)
        b0, b1 = machine.read(out_buf, 2)
        actuals.append((eax & 0xFF, state["call"], b0, b1))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, out_buf)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, out_buf, defect=defect)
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
