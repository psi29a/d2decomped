#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00526200: UTF-8 single-character byte-length validator (table 0x7309b8).

    cd tools/emu && .venv/bin/python utf8_char_len.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00526200
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00526200
CALL_LIMIT = 50000

TABLE = (
    (0x80, 0x00, 0x0000007F, 0x00000000),
    (0xE0, 0xC0, 0x000007FF, 0x00000080),
    (0xF0, 0xE0, 0x0000FFFF, 0x00000800),
    (0xF8, 0xF0, 0x001FFFFF, 0x00010000),
    (0xFC, 0xF8, 0x03FFFFFF, 0x00200000),
    (0xFE, 0xFC, 0x7FFFFFFF, 0x04000000),
)

CLAIMS = (
    "allow_zero_len",
    "allow_overlong",
    "ignore_bad_continuation",
    "ignore_truncation",
    "return_zero_on_error",
    "off_by_one_len",
)


class CaseFailure(Exception):
    pass


def simulate(data, max_bytes, claim=None):
    err = 0 if claim == "return_zero_on_error" else 0xFFFFFFFF
    if max_bytes <= 0:
        if claim == "allow_zero_len" and max_bytes == 0 and data:
            max_bytes = 1
        else:
            return err
    b0 = data[0]
    acc = b0
    for idx, (mask, tag, cp_mask, cp_min) in enumerate(TABLE, start=1):
        if (b0 & mask) == tag:
            cp = acc & cp_mask
            if cp < cp_min and claim != "allow_overlong":
                return err
            return (idx + 1) if claim == "off_by_one_len" else idx
        if max_bytes <= idx and claim != "ignore_truncation":
            return err
        if idx >= len(data):
            return err
        c = data[idx] ^ 0x80
        if (c & 0xC0) != 0 and claim != "ignore_bad_continuation":
            return err
        acc = ((acc << 6) | c) & 0xFFFFFFFF
    return err


def fixed_cases():
    return [
        (b"A", 0),                       # max_bytes == 0
        (b"A", -3),                      # negative max_bytes
        (b"A", 1),                       # 1-byte ASCII
        (b"\xc3\xa9", 2),              # 2-byte valid (U+00E9)
        (b"\xc0\xaf", 2),              # 2-byte overlong
        (b"\xc3\xa9", 1),              # 2-byte truncated
        (b"\xc3\x20", 2),              # 2-byte bad continuation
        (b"\xe2\x82\xac", 3),         # 3-byte valid (U+20AC)
        (b"\xe0\x80\xaf", 3),         # 3-byte overlong
        (b"\xf0\x9f\x98\x80", 4),    # 4-byte valid (U+1F600)
        (b"\xf8\x88\x80\x80\x80", 5),          # 5-byte valid
        (b"\xfc\x84\x80\x80\x80\x80", 6),     # 6-byte valid
        (b"\xfe\x80\x80\x80\x80\x80\x80", 7),# invalid 0xfe lead
        (b"\x80", 1),                   # stray continuation byte
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        ln = rng.randrange(1, 8)
        raw = bytes(rng.randrange(0, 256) for _ in range(ln))
        mb = rng.choice((-1, 0, 1, 2, 3, 4, ln))
        cases.append((raw, mb))
    return cases


def verify(machine, buf, case, claim=None):
    data, max_bytes = case
    mu = machine.mu
    mu.mem_write(buf, data + b"\x00" * 8)

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got = machine.call(FUNC, max_bytes & 0xFFFFFFFF, regs={"eax": buf}, limit=CALL_LIMIT)
    want = simulate(data, max_bytes, claim)
    diffs = []
    if got != want:
        diffs.append(f"ret={got:#x} want {want:#x} for {data.hex()} max={max_bytes}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, buf, cases, claim=None):
    for case in cases:
        verify(machine, buf, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00526200 (utf8_char_len)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    buf = machine.alloc(0x40)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, buf, cases)
    print(f"FUN_00526200 (utf8_char_len): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, buf, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
