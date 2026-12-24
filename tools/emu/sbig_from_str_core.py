#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004234b0: Parse decimal ASCII string (EAX) into SBig number (ECX) via mul-10 + add.

    cd tools/emu && .venv/bin/python sbig_from_str_core.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004234b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004234B0
SBIG_ZERO = 0x00422CC0
SBIG_MUL_QWORD = 0x004227A0
SBIG_ADD_DIGIT = 0x004221F0
CALL_LIMIT = 40000

CLAIMS = (
    "skip_zero_init",
    "wrong_radix",
    "wrong_mul_hi",
    "wrong_ascii_offset",
    "stop_after_one_digit",
    "swap_mul_add_order",
)


def model(dst, text_bytes, defect=None):
    dst &= 0xFFFFFFFF
    events = []
    if defect != "skip_zero_init":
        events.append(("zero", dst))
    seq = text_bytes[:1] if defect == "stop_after_one_digit" else text_bytes
    radix = 16 if defect == "wrong_radix" else 10
    mul_hi = 1 if defect == "wrong_mul_hi" else 0
    sub_off = 0x31 if defect == "wrong_ascii_offset" else 0x30
    for b in seq:
        sb = b - 256 if b >= 128 else b
        digit = (sb - sub_off) & 0xFFFFFFFF
        emul = ("mul", dst, dst, radix, mul_hi)
        eadd = ("add", dst, digit, dst)
        if defect == "swap_mul_add_order":
            events.append(eadd)
            events.append(emul)
        else:
            events.append(emul)
            events.append(eadd)
    return tuple(events)


def fixed_cases():
    return [
        (0x10001000, b""),
        (0x10001000, b"0"),
        (0x20002000, b"42"),
        (0x30003000, b"1234567890"),
        (0x40004000, b"\x80\xff"),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    digits = b"0123456789"
    for _ in range(count):
        n = rng.randint(0, 12)
        s = bytes(rng.choice(digits) for _ in range(n))
        cases.append((rng.getrandbits(32), s))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4234B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    str_buf = machine.alloc(0x40)
    events = []

    def on_zero(e):
        events.append(("zero", e.mu.reg_read(UC_X86_REG_EDI)))
        return 0

    def on_mul(e):
        events.append(("mul", e.mu.reg_read(UC_X86_REG_ESI), e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_add(e):
        events.append((
            "add",
            e.mu.reg_read(UC_X86_REG_ESI),
            e.mu.reg_read(UC_X86_REG_ECX),
            e.arg(0),
        ))
        return 0

    machine.hook(SBIG_ZERO, on_zero, 0)
    machine.hook(SBIG_MUL_QWORD, on_mul, 3)
    machine.hook(SBIG_ADD_DIGIT, on_add, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for dst, text_bytes in cases:
        machine.mu.mem_write(str_buf, text_bytes + b"\x00")
        events.clear()
        machine.call(FUNC, ecx=dst, regs={"eax": str_buf}, limit=CALL_LIMIT)
        actuals.append(tuple(events))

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
