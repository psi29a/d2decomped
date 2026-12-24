#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045e890: Unpack S->C packet 0x81 and call FUN_00478bb0.

    cd tools/emu && .venv/bin/python client_pkt_81_merc_add.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045e890
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045E890
DISPATCH = 0x00478BB0
CALL_LIMIT = 5000

CLAIMS = (
    "swap_ecx_edx",
    "sign_extend_b1",
    "sign_extend_w2",
    "swap_struct_fields",
    "nonzero_struct_pad",
    "zero_return_value",
)


def s8_u32(v):
    v &= 0xFF
    return (v - 0x100) & 0xFFFFFFFF if (v & 0x80) else v


def s16_u32(v):
    v &= 0xFFFF
    return (v - 0x10000) & 0xFFFFFFFF if (v & 0x8000) else v


def model(b1, w2, d4, d8, dc, d10, ret_val, defect=None):
    ecx = d4 if defect == "swap_ecx_edx" else d8
    edx = d8 if defect == "swap_ecx_edx" else d4
    a0 = s8_u32(b1) if defect == "sign_extend_b1" else (b1 & 0xFF)
    a1 = s16_u32(w2) if defect == "sign_extend_w2" else (w2 & 0xFFFF)
    s0, s1 = (d10, dc) if defect == "swap_struct_fields" else (dc, d10)
    s2 = 1 if defect == "nonzero_struct_pad" else 0
    ret = 0 if defect == "zero_return_value" else (ret_val & 0xFFFFFFFF)
    return (ret, ((ecx, edx, a0, a1, (s0, s1, s2)),))


def fixed_cases():
    return [
        (0x80, 0x8001, 0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55),
        (0x01, 0x0002, 0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCCCC, 0xDDDDDDDD, 1),
        (0xFF, 0xFFFF, 0, 1, 2, 3, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((
            rng.getrandbits(8),
            rng.getrandbits(16),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45E890)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt = machine.alloc(0x20)
    state = {"calls": [], "ret": 0}

    def on_dispatch(e):
        ptr = e.arg(2)
        tup = (e.r32(ptr), e.r32(ptr + 4), e.r32(ptr + 8))
        state["calls"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            tup,
        ))
        return state["ret"]

    machine.hook(DISPATCH, on_dispatch, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for b1, w2, d4, d8, dc, d10, ret_val in cases:
        state["calls"].clear()
        state["ret"] = ret_val
        machine.mu.mem_write(pkt, struct.pack("<BBHIIII", 0x81, b1, w2, d4, d8, dc, d10))
        eax = machine.call(FUNC, ecx=pkt, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["calls"])))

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
