#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00513330: GDI driver Smacker video close (vtable +0x48).

    cd tools/emu && .venv/bin/python gdi_smack_video_close.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00513330
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00513330
FOG_FREE = 0x0040B3C0
IAT_SMACK_CLOSE = 0x006CC608
BUF_GLOBAL = 0x008816B0
SRC_FILE = 0x006DE20C
CALL_LIMIT = 20000

CLAIMS = (
    "free_when_null_buf",
    "skip_clear_buf_global",
    "wrong_free_line",
    "wrong_kind_tag",
    "close_when_null_handle",
    "skip_clear_handle",
)


def model(buf_ptr, handle, kind, defect=None):
    free_call = None
    out_buf = buf_ptr
    if buf_ptr != 0 or defect == "free_when_null_buf":
        line = 0xF1 if defect == "wrong_free_line" else 0xF0
        free_call = (buf_ptr, SRC_FILE, line, 0)
        if defect != "skip_clear_buf_global":
            out_buf = 0
    tag = 0x62 if defect == "wrong_kind_tag" else 0x73
    close_arg = None
    out_handle = handle
    if (kind & 0xFF) == tag and (handle != 0 or defect == "close_when_null_handle"):
        close_arg = handle
        if defect != "skip_clear_handle":
            out_handle = 0
    return (free_call, out_buf, close_arg, out_handle, kind & 0xFF)


def fixed_cases():
    return [
        (0, 0, 0x73),
        (0x10000, 0x20000, 0x73),
        (0x10000, 0, 0x73),
        (0, 0x20000, 0x62),
        (0x30000, 0x40000, 0x00),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        buf = 0 if rng.random() < 0.4 else rng.randint(1, 0xFFFFFFFF)
        hdl = 0 if rng.random() < 0.4 else rng.randint(1, 0xFFFFFFFF)
        kind = rng.choice([0x73, 0x62, 0x00, rng.randint(0, 255)])
        cases.append((buf, hdl, kind))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x513330)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    vid_buf = machine.alloc(0x10)
    state = {"free": None, "close": None}

    def h_free(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["free"] = (ecx, edx, e.arg(0), e.arg(1))
        return 0

    def h_smack_close(e):
        state["close"] = e.arg(0)
        return 0, 1

    machine.hook(FOG_FREE, h_free, 2)
    machine.slots[machine.r32(IAT_SMACK_CLOSE)] = ("_SmackClose@4", h_smack_close)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for buf_ptr, handle, kind in cases:
        state["free"] = None
        state["close"] = None
        machine.w32(BUF_GLOBAL, buf_ptr)
        machine.w32(vid_buf, handle)
        machine.mu.mem_write(vid_buf + 4, bytes([kind & 0xFF]))
        machine.call(FUNC, ecx=vid_buf, limit=CALL_LIMIT)
        actuals.append((
            state["free"],
            machine.r32(BUF_GLOBAL),
            state["close"],
            machine.r32(vid_buf),
            machine.read(vid_buf + 4, 1)[0],
        ))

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
