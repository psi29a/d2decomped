#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045e810: S->C packet 0x78 handler copying 21 bytes to stack and calling FUN_004b9010.

    cd tools/emu && .venv/bin/python pkt_0x78_copy_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045e810
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045E810
CALLEE = 0x004B9010
PKT_LEN = 21
CALL_LIMIT = 20000

CLAIMS = (
    "pass_original_ptr",
    "drop_last_byte",
    "swap_dwords_0_1",
    "swap_dwords_3_4",
    "skip_callee",
    "wrong_return_val",
)


def model(payload, callee_ret, defect=None):
    if defect == "skip_callee":
        return (0, ())
    buf = bytearray(payload)
    if defect == "drop_last_byte":
        buf[20] ^= 0xFF
    elif defect == "swap_dwords_0_1":
        buf[0:4], buf[4:8] = buf[4:8], buf[0:4]
    elif defect == "swap_dwords_3_4":
        buf[12:16], buf[16:20] = buf[16:20], buf[12:16]
    is_copy = defect != "pass_original_ptr"
    ret = 0 if defect == "wrong_return_val" else (callee_ret & 0xFFFFFFFF)
    return (ret, ((is_copy, bytes(buf)),))


def fixed_cases():
    return [
        (bytes(range(1, 22)), 0x12345678),
        (bytes([0x78] + [0xAA] * 19 + [0x55]), 0),
        (bytes([0x78] + list(range(20, 0, -1))), 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.randbytes(PKT_LEN), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45E810)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt = machine.alloc(0x40)
    state = {"events": [], "callee_ret": 0}

    def on_callee(e):
        ptr = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        buf = bytes(e.mu.mem_read(ptr, PKT_LEN))
        state["events"].append((ptr != pkt, buf))
        return state["callee_ret"]

    machine.hook(CALLEE, on_callee, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for payload, callee_ret in cases:
        machine.mu.mem_write(pkt, payload)
        state["events"].clear()
        state["callee_ret"] = callee_ret & 0xFFFFFFFF
        eax = machine.call(FUNC, ecx=pkt, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
