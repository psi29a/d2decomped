#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00448150: Zero stack buffer, convert UTF-8 string (arg1), format, and post with colour 0.

    cd tools/emu && .venv/bin/python chat_format_tbl_and_post_default.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00448150
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00448150
FN_CONVERT_UTF8 = 0x00526E40
FN_FORMAT = 0x00446A90
FN_POST_CHAT = 0x0043E610
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_return_zero",
    "wrong_buf_cap",
    "skip_zero_init",
    "wrong_text_arg_slot",
    "skip_format_call",
    "nonzero_post_colour",
)


def fixed_cases():
    return [
        (0xAAAA, 0),
        (0xBBBB, 1),
        (0x1111, 0x1388),
        (0x2222, 0x2710),
        (0x3333, 0xFFFF),
        (0x4444, 0x12345678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(count)]


def model(arg0, utf8_ptr, defect=None):
    arg0 &= 0xFFFFFFFF
    utf8_ptr &= 0xFFFFFFFF
    ret = 0 if defect == "wrong_return_zero" else 1
    zeroed = defect != "skip_zero_init"
    cap = 0x200 if defect == "wrong_buf_cap" else 0x240
    used_ptr = arg0 if defect == "wrong_text_arg_slot" else utf8_ptr
    events = [("convert", used_ptr, cap, zeroed)]
    if defect != "skip_format_call":
        events.append(("fmt", True))
    post_col = 1 if defect == "nonzero_post_colour" else 0
    events.append(("post", post_col, True))
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x448150)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "buf": 0}

    def h_convert(e):
        buf = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        cap = e.arg(0)
        raw = e.read(buf, 0x480)
        state["buf"] = buf
        state["events"].append(("convert", edx, cap, all(b == 0 for b in raw)))
        return 0

    def h_fmt(e):
        state["events"].append(("fmt", e.arg(0) == state["buf"]))
        return 0

    def h_post(e):
        buf = e.mu.reg_read(UC_X86_REG_ECX)
        col = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("post", col, buf == state["buf"]))
        return 0

    machine.hook(FN_CONVERT_UTF8, h_convert, 1)
    machine.hook(FN_FORMAT, h_fmt, 1)
    machine.hook(FN_POST_CHAT, h_post, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    sp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    poison = b"\xA5" * 0xFF0
    for arg0, utf8_ptr in cases:
        state["events"] = []
        state["buf"] = 0
        machine.mu.mem_write(sp0 - 0x1000, poison)
        eax = machine.call(FUNC, arg0, utf8_ptr, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
