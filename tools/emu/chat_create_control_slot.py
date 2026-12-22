#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043e9d0: Create a chat UI control from table 0x70ce50 and append to 0x77ada8[0..31].

    cd tools/emu && .venv/bin/python chat_create_control_slot.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043e9d0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043E9D0
G_COUNT = 0x0077BBE8
G_SLOTS = 0x0077ADA8
DESC_BASE = 0x0070CE50
FN_ERR_STR = 0x00408090
FN_LOG_ERR = 0x00408A60
FN_EXIT = 0x00681E09
FN_CREATE_CTRL = 0x004F93C0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_max_slots_31",
    "wrong_desc_stride",
    "wrong_desc_base",
    "dont_store_ctrl",
    "dont_increment_count",
    "skip_fatal_on_full",
)


def fixed_cases():
    return [
        (0, 0, 0x11110001),
        (1, 3, 0x11110002),
        (31, 5, 0x11110003),
        (32, 0, 0x11110004),
        (40, 2, 0x11110005),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.choice((0, 1, 15, 30, 31, 32, 33)), rng.randint(0, 20), rng.getrandbits(32))
        for _ in range(count)
    ]


def model(cnt, desc_idx, ctrl_handle, defect=None):
    max_slots = 31 if defect == "wrong_max_slots_31" else 32
    if cnt >= max_slots:
        if defect == "skip_fatal_on_full":
            return (False, None, cnt, 0)
        return (True, None, cnt, 0)
    stride = 0x20 if defect == "wrong_desc_stride" else 0x30
    base = 0x0070CE00 if defect == "wrong_desc_base" else DESC_BASE
    desc_ptr = (base + desc_idx * stride) & 0xFFFFFFFF
    stored = 0 if defect == "dont_store_ctrl" else (ctrl_handle & 0xFFFFFFFF)
    new_cnt = cnt if defect == "dont_increment_count" else (cnt + 1)
    return (False, desc_ptr, new_cnt, stored)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43E9D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    st = {"fatal": False, "desc": None, "ctrl": 0}

    def h_err_str(e):
        assert e.arg(0) == 0x1475
        return 0xCAFE

    def h_log_err(e):
        assert e.arg(0) == 0x006CC837
        assert e.arg(1) == 0xCAFE
        return 0

    def h_exit(e):
        assert e.arg(0) == 0xFFFFFFFF
        st["fatal"] = True
        e.mu.emu_stop()
        return 0

    def h_create(e):
        st["desc"] = e.arg(0)
        return st["ctrl"]

    machine.hook(FN_ERR_STR, h_err_str, 0)
    machine.hook(FN_LOG_ERR, h_log_err, 0)
    machine.hook(FN_EXIT, h_exit, 0)
    machine.hook(FN_CREATE_CTRL, h_create, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for cnt, desc_idx, ctrl_handle in cases:
        st["fatal"] = False
        st["desc"] = None
        st["ctrl"] = ctrl_handle
        machine.w32(G_COUNT, cnt)
        if 0 <= cnt < 32:
            machine.w32(G_SLOTS + cnt * 4, 0)
        machine.call(FUNC, regs={"eax": desc_idx}, limit=CALL_LIMIT)
        stored = machine.r32(G_SLOTS + cnt * 4) if (0 <= cnt < 32 and not st["fatal"]) else 0
        actuals.append((st["fatal"], st["desc"], machine.r32(G_COUNT), stored))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
