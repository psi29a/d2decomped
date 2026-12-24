#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00449cd0: Copy global MCP realm strings (0x799294, 0x798f60) and return DAT_00798f58.

    cd tools/emu && .venv/bin/python mcp_realm_strings_get.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00449cd0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00449CD0
SRC1 = 0x00799294
SRC2 = 0x00798F60
G_FLAG = 0x00798F58
BUF_LEN = 32
CALL_LIMIT = 20000

CLAIMS = (
    "swap_src_strings",
    "skip_first_copy",
    "skip_second_copy",
    "omit_nul_terminator_dst1",
    "omit_nul_terminator_dst2",
    "return_zero_instead_of_flag",
)


def apply_copy(src_bytes, omit_nul, skip):
    buf = bytearray([0xAA] * BUF_LEN)
    if skip:
        return bytes(buf)
    n = len(src_bytes)
    buf[:n] = src_bytes
    if not omit_nul:
        buf[n] = 0
    return bytes(buf)


def model(s1, s2, flag, defect=None):
    a, b = (s2, s1) if defect == "swap_src_strings" else (s1, s2)
    out1 = apply_copy(a, defect == "omit_nul_terminator_dst1", defect == "skip_first_copy")
    out2 = apply_copy(b, defect == "omit_nul_terminator_dst2", defect == "skip_second_copy")
    ret = 0 if defect == "return_zero_instead_of_flag" else flag
    return (ret, out1, out2)


def fixed_cases():
    return [
        (b"", b"", 0),
        (b"Europe", b"RealmOne", 1),
        (b"A", b"BCDEF", 0x12345678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    alphabet = b"abcdefghijklmnopqrstuvwxyz0123456789_-"
    cases = list(fixed_cases())
    for _ in range(count):
        n1 = rng.randint(0, 20)
        n2 = rng.randint(0, 20)
        s1 = bytes(rng.choice(alphabet) for _ in range(n1))
        s2 = bytes(rng.choice(alphabet) for _ in range(n2))
        cases.append((s1, s2, rng.choice((0, 1, rng.getrandbits(32)))))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x449CD0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    dst1 = machine.alloc(BUF_LEN)
    dst2 = machine.alloc(BUF_LEN)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for s1, s2, flag in cases:
        machine.mu.mem_write(SRC1, s1 + bytes(1))
        machine.mu.mem_write(SRC2, s2 + bytes(1))
        machine.w32(G_FLAG, flag)
        machine.mu.mem_write(dst1, bytes([0xAA] * BUF_LEN))
        machine.mu.mem_write(dst2, bytes([0xAA] * BUF_LEN))
        eax = machine.call(FUNC, dst1, dst2, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.read(dst1, BUF_LEN), machine.read(dst2, BUF_LEN)))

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
