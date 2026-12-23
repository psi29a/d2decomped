#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004497f0: Uppercase one CD-key character and XOR it with key bits (<= '7') or index bit (< 'A').

    cd tools/emu && .venv/bin/python cdkey_decode_char_step.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004497f0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004497F0
FN_TOUPPER = 0x00685385
CALL_LIMIT = 20000

CLAIMS = (
    "skip_toupper",
    "strict_lt_0x37",
    "wrong_key_mask",
    "skip_key_shift",
    "include_0x41_in_mid",
    "wrong_index_mask",
)


def s8(v):
    v &= 0xFF
    return v - 0x100 if v & 0x80 else v


def ascii_toupper(c):
    c &= 0xFF
    return c - 0x20 if 0x61 <= c <= 0x7A else c


def model(ch, idx, key_val, defect=None):
    c = (ch & 0xFF) if defect == "skip_toupper" else ascii_toupper(ch)
    key = key_val & 0xFFFFFFFF

    cond_low = (s8(c) < 0x37) if defect == "strict_lt_0x37" else (s8(c) <= 0x37)
    if cond_low:
        mask = 0x3 if defect == "wrong_key_mask" else 0x7
        out_c = (c ^ (key & mask)) & 0xFF
        out_k = key if defect == "skip_key_shift" else (key >> 3)
        return (out_c, out_k)

    cond_mid = (s8(c) <= 0x41) if defect == "include_0x41_in_mid" else (s8(c) < 0x41)
    if cond_mid:
        imask = 0x3 if defect == "wrong_index_mask" else 0x1
        out_c = (c ^ (idx & imask)) & 0xFF
        return (out_c, key)

    return (c, key)


def fixed_cases():
    return [
        (ord("0"), 0, 0x12345678),
        (ord("7"), 3, 0x8765432F),
        (ord("8"), 3, 0x8765432F),
        (ord("9"), 2, 0x8765432F),
        (ord("A"), 3, 0xABCDEF01),
        (ord("a"), 3, 0xABCDEF01),
        (ord("z"), 1, 0xFFFFFFFF),
        (0x80, 3, 0xF0F0F0F7),
        (0x40, 3, 0x000000FF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        ch = rng.choice((0x30, 0x37, 0x38, 0x39, 0x40, 0x41, 0x61, 0x7A, 0x80, 0xFF, rng.randint(0, 255)))
        idx = rng.getrandbits(32)
        key = rng.getrandbits(32)
        cases.append((ch, idx, key))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4497F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)

    def h_toupper(e):
        return ascii_toupper(e.arg(0))

    machine.hook(FN_TOUPPER, h_toupper, 0)

    char_buf = machine.alloc(0x10)
    key_buf = machine.alloc(0x10)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ch, idx, key_val in cases:
        machine.mu.mem_write(char_buf, bytes([ch & 0xFF]))
        machine.w32(key_buf, key_val & 0xFFFFFFFF)
        machine.call(FUNC, key_buf, ecx=char_buf, edx=idx, limit=CALL_LIMIT)
        out_c = machine.mu.mem_read(char_buf, 1)[0]
        out_k = machine.r32(key_buf)
        actuals.append((out_c, out_k))

    for idx_c, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx_c} mismatch: actual={act} expected={exp}"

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
