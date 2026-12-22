#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043f510: Shift chat history ring down by 1 slot, copy ESI line to slot 0, clamp count <= 10.

    cd tools/emu && .venv/bin/python chatdlg_history_push.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043f510
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043F510
G_HIST_BASE = 0x0077B1D8
G_HIST_SLOT1 = 0x0077B2D8
G_HIST_CNT = 0x0077BD50
FN_MEMMOVE = 0x00683840
SHIFT_BYTES = 0x900
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_memmove_size",
    "swap_memmove_dst_src",
    "omit_nul_terminator",
    "skip_increment_count",
    "off_by_one_clamp_nine",
    "no_clamp_at_ten",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    return [
        (0, b""),
        (0, b"hello"),
        (8, b"/w user hi"),
        (9, b"ninth"),
        (10, b"tenth"),
        (15, b"clamped"),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    alphabet = b"abcdefghijklmnopqrstuvwxyz0123456789 /!_"
    out = []
    for _ in range(count):
        cnt = rng.choice((-1, 0, 1, 5, 8, 9, 10, 11, 20))
        slen = rng.randint(0, 32)
        s = bytes(rng.choice(alphabet) for _ in range(slen))
        out.append((cnt, s))
    return out


def model(init_cnt, text, defect=None):
    if defect == "swap_memmove_dst_src":
        mv = (G_HIST_BASE, G_HIST_SLOT1, SHIFT_BYTES)
    elif defect == "wrong_memmove_size":
        mv = (G_HIST_SLOT1, G_HIST_BASE, 0x800)
    else:
        mv = (G_HIST_SLOT1, G_HIST_BASE, SHIFT_BYTES)
    copied = (text + b"X") if defect == "omit_nul_terminator" else (text + b"\x00")
    c = s32(init_cnt)
    if defect != "skip_increment_count":
        c += 1
    if defect == "off_by_one_clamp_nine":
        if c >= 9:
            c = 9
    elif defect != "no_clamp_at_ten":
        if c >= 10:
            c = 10
    return (mv, copied, c & 0xFFFFFFFF)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43F510)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    line_buf = machine.alloc(0x100)
    state = {"mv": None}

    def on_memmove(e):
        dst, src, n = e.arg(0), e.arg(1), e.arg(2)
        state["mv"] = (dst, src, n)
        return dst

    machine.hook(FN_MEMMOVE, on_memmove, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for init_cnt, text in cases:
        state["mv"] = None
        machine.w32(G_HIST_CNT, init_cnt & 0xFFFFFFFF)
        machine.mu.mem_write(G_HIST_BASE, b"X" * (len(text) + 4))
        machine.mu.mem_write(line_buf, text + b"\x00")
        machine.call(FUNC, regs={"esi": line_buf}, limit=CALL_LIMIT)
        copied = machine.read(G_HIST_BASE, len(text) + 1)
        act = (state["mv"], copied, machine.r32(G_HIST_CNT))
        actuals.append(act)
        exp = model(init_cnt, text)
        assert act == exp, f"mismatch {(init_cnt, text)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
