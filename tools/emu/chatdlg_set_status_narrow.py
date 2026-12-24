#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00446b30: Widen a narrow string into a zeroed stack buffer and pass it to FUN_0043e630.

    cd tools/emu && .venv/bin/python chatdlg_set_status_narrow.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00446b30
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00446B30
NARROW_TO_WIDE = 0x00526F20
CHAT_SET_BOX = 0x0043E630
BUF_BYTES = 0x480
WIDE_CAP = 0x240
CALL_LIMIT = 40000

CLAIMS = (
    "skip_zero_init",
    "wrong_wide_cap",
    "wrong_narrow_src_edx",
    "skip_display_call",
    "mismatched_buf_ptr",
    "wrong_return_val",
)


def fixed_cases():
    return [
        (0x1000, b"hi"),
        (0x2000, b"Battle.net"),
        (0x3000, b""),
        (0x4000, b"test message 123"),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            bytes(rng.randint(32, 126) for _ in range(rng.randint(0, 32))),
        )
        for _ in range(count)
    ]


def model(src_ptr, payload, defect=None):
    zeroed = False if defect == "skip_zero_init" else True
    cap = (WIDE_CAP - 1) if defect == "wrong_wide_cap" else WIDE_CAP
    src = ((src_ptr + 1) & 0xFFFFFFFF) if defect == "wrong_narrow_src_edx" else (src_ptr & 0xFFFFFFFF)
    events = [("narrow_to_wide", zeroed, src, cap)]
    if defect != "skip_display_call":
        same_buf = False if defect == "mismatched_buf_ptr" else True
        events.append(("set_box", same_buf, payload.decode("ascii").encode("utf-16-le")))
    ret = 0 if defect == "wrong_return_val" else 1
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x446B30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "payload": b"", "buf_addr": 0}

    def on_widen(e):
        dst = e.mu.reg_read(UC_X86_REG_ECX)
        src = e.mu.reg_read(UC_X86_REG_EDX)
        cap = e.arg(0)
        zeroed = e.read(dst, BUF_BYTES) == b"\x00" * BUF_BYTES
        state["buf_addr"] = dst
        wide = state["payload"].decode("ascii").encode("utf-16-le")
        e.mu.mem_write(dst, wide + b"\x00\x00")
        state["events"].append(("narrow_to_wide", zeroed, src, cap))
        return dst

    def on_set_box(e):
        buf = e.mu.reg_read(UC_X86_REG_ECX)
        wlen = len(state["payload"]) * 2
        state["events"].append(("set_box", buf == state["buf_addr"], e.read(buf, wlen)))
        return 1

    machine.hook(NARROW_TO_WIDE, on_widen, 1)
    machine.hook(CHAT_SET_BOX, on_set_box, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for src_ptr, payload in cases:
        state["events"].clear()
        state["payload"] = payload
        state["buf_addr"] = 0
        ret = machine.call(FUNC, edx=src_ptr, limit=CALL_LIMIT)
        actuals.append((ret, tuple(state["events"])))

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
