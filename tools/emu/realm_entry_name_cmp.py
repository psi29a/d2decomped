#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00430b00: qsort comparator for double-indirect NUL-terminated strings (**a vs **b).

    cd tools/emu && .venv/bin/python realm_entry_name_cmp.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00430b00
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00430B00
CALL_LIMIT = 5000

CLAIMS = (
    "invert_order",
    "signed_byte_cmp",
    "stop_after_one_byte",
    "ignore_odd_byte",
    "always_equal",
    "reverse_on_prefix",
)


def s8(v):
    return v - 256 if v >= 128 else v


def model(s1, s2, defect=None):
    if defect == "always_equal":
        return 0
    if defect == "stop_after_one_byte":
        s1, s2 = s1[:1], s2[:1]
    elif defect == "ignore_odd_byte":
        s1, s2 = s1[0::2], s2[0::2]
    if defect == "signed_byte_cmp":
        a = [s8(b) for b in s1]
        b = [s8(b) for b in s2]
    else:
        a = list(s1)
        b = list(s2)
    if a == b:
        res = 0
    elif a < b:
        res = -1
    else:
        res = 1
    if defect == "reverse_on_prefix" and (s1.startswith(s2) or s2.startswith(s1)) and s1 != s2:
        res = -res
    if defect == "invert_order":
        res = -res
    return res & 0xFFFFFFFF


def fixed_cases():
    return [
        (b"", b""),
        (b"a", b"ab"),
        (b"ab", b"a"),
        (b"aa", b"ab"),
        (b"ab", b"aa"),
        (b"abc", b"abd"),
        (bytes([0x80]), bytes([0x7F])),
        (b"USEast", b"USWest"),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    alphabet = [0x20, 0x41, 0x61, 0x62, 0x7F, 0x80, 0xFF]
    for _ in range(count):
        n1 = rng.randint(0, 12)
        n2 = rng.randint(0, 12)
        s1 = bytes(rng.choice(alphabet) for _ in range(n1))
        s2 = bytes(rng.choice(alphabet) for _ in range(n2))
        out.append((s1, s2))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x430B00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ptr_a = machine.alloc(0x10)
    ptr_b = machine.alloc(0x10)
    rec_a = machine.alloc(0x10)
    rec_b = machine.alloc(0x10)
    str_a = machine.alloc(0x40)
    str_b = machine.alloc(0x40)
    machine.w32(ptr_a, rec_a)
    machine.w32(ptr_b, rec_b)
    machine.w32(rec_a, str_a)
    machine.w32(rec_b, str_b)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for s1, s2 in cases:
        machine.mu.mem_write(str_a, s1 + bytes([0]))
        machine.mu.mem_write(str_b, s2 + bytes([0]))
        eax = machine.call(FUNC, ptr_a, ptr_b, cdecl=True, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act:#x} expected={exp:#x}"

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
