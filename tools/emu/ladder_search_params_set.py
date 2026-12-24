#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00443d10: Copy ladder search name (EAX) into 0x798cd4 and store two flags.

    cd tools/emu && .venv/bin/python ladder_search_params_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00443d10
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00443D10
DAT_NAME = 0x00798CD4
DAT_FLAG1 = 0x00798CE4
DAT_FLAG2 = 0x00798CE8
CALL_LIMIT = 20000

CLAIMS = (
    "skip_nul_terminator",
    "skip_first_byte",
    "wrong_dst_offset",
    "swap_flags",
    "skip_flag1",
    "skip_flag2",
)


def model(name_bytes, flag1, flag2, old_f1, old_f2, defect=None):
    buf = bytearray([0xAA] * 16)
    src = name_bytes[1:] if defect == "skip_first_byte" else name_bytes
    start = 1 if defect == "wrong_dst_offset" else 0
    for i, b in enumerate(src):
        if start + i < 16:
            buf[start + i] = b
    if defect != "skip_nul_terminator" and start + len(src) < 16:
        buf[start + len(src)] = 0
    f1 = flag1 & 0xFFFFFFFF
    f2 = flag2 & 0xFFFFFFFF
    if defect == "swap_flags":
        out1, out2 = f2, f1
    elif defect == "skip_flag1":
        out1, out2 = old_f1 & 0xFFFFFFFF, f2
    elif defect == "skip_flag2":
        out1, out2 = f1, old_f2 & 0xFFFFFFFF
    else:
        out1, out2 = f1, f2
    return (bytes(buf), out1, out2)


def fixed_cases():
    return [
        (b"", 1, 2, 0x11, 0x22),
        (b"A", 0x10, 0x20, 0x33, 0x44),
        (b"Sorceress", 0xDEAD, 0xBEEF, 0x55, 0x66),
        (b"0123456789abcde", 0, 0xFFFFFFFF, 0x77, 0x88),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    alpha = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
    for _ in range(count):
        n = rng.randint(0, 15)
        s = bytes(rng.choice(alpha) for _ in range(n))
        cases.append((
            s,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x443D10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    src_buf = machine.alloc(0x40)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for name_bytes, flag1, flag2, old_f1, old_f2 in cases:
        machine.mu.mem_write(src_buf, name_bytes + b"\x00")
        machine.mu.mem_write(DAT_NAME, bytes([0xAA] * 16))
        machine.w32(DAT_FLAG1, old_f1)
        machine.w32(DAT_FLAG2, old_f2)
        machine.call(FUNC, flag1, flag2, regs={"eax": src_buf}, limit=CALL_LIMIT)
        actuals.append((
            machine.read(DAT_NAME, 16),
            machine.r32(DAT_FLAG1),
            machine.r32(DAT_FLAG2),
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
