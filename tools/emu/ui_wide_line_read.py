#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0049d310: Read one UTF-16 line from *EDI into dst (max EBX chars).

    cd tools/emu && .venv/bin/python ui_wide_line_read.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049d310
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0049D310
FN_MEMSET = 0x00681EF0
BUF_CAP = 32
CALL_LIMIT = 20000

CLAIMS = (
    "no_zero_dst",
    "wrong_memset_size",
    "copy_newline_into_dst",
    "no_skip_newline",
    "off_by_one_max_chars",
    "ignore_zero_max_chars",
)


def model(src_units, max_chars, defect=None):
    dst = [0xBEEF] * BUF_CAP
    m_size = max_chars if defect == "wrong_memset_size" else max_chars * 2
    if defect != "no_zero_dst":
        for i in range(min(m_size // 2, BUF_CAP)):
            dst[i] = 0
    pos = 0
    limit = max_chars
    if defect == "off_by_one_max_chars" and limit > 0:
        limit -= 1
    elif defect == "ignore_zero_max_chars" and limit == 0:
        limit = 1
    if limit > 0:
        written = 0
        while written < limit:
            ch = src_units[pos]
            if ch == 0x000A:
                if defect == "copy_newline_into_dst":
                    dst[written] = ch
                if defect != "no_skip_newline":
                    pos += 1
                break
            dst[written] = ch
            pos += 1
            written += 1
    return (m_size, tuple(dst), pos)


def fixed_cases():
    return [
        ((0x41, 0x42, 0x0A, 0x43), 8),
        ((0x0A, 0x41, 0x42), 4),
        ((0x41, 0x42, 0x43, 0x0A), 3),
        ((0x41, 0x42, 0x43), 0),
        ((0x41, 0x42, 0x43, 0x44), 2),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(1, 20)
        units = tuple(rng.choice([0x0A, 0x41, 0x42, 0x43, 0x30, 0x20, 0x1234]) for _ in range(n)) + (0x0A,)
        max_chars = rng.randint(0, 12)
        cases.append((units, max_chars))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x49D310)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    dst_buf = machine.alloc(BUF_CAP * 2)
    src_buf = machine.alloc(0x100)
    cursor_cell = machine.alloc(4)
    state = {"memset_size": None}

    def on_memset(e):
        dst = e.arg(0)
        val = e.arg(1) & 0xFF
        cnt = e.arg(2)
        state["memset_size"] = cnt
        e.mu.mem_write(dst, bytes([val]) * cnt)
        return dst

    machine.hook(FN_MEMSET, on_memset, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for units, max_chars in cases:
        state["memset_size"] = None
        machine.mu.mem_write(dst_buf, struct.pack(f"<{BUF_CAP}H", *([0xBEEF] * BUF_CAP)))
        machine.mu.mem_write(src_buf, struct.pack(f"<{len(units)}H", *units))
        machine.w32(cursor_cell, src_buf)
        machine.call(
            FUNC,
            dst_buf,
            regs={"ebx": max_chars, "edi": cursor_cell},
            limit=CALL_LIMIT,
        )
        out_units = struct.unpack(f"<{BUF_CAP}H", machine.read(dst_buf, BUF_CAP * 2))
        new_pos = (machine.r32(cursor_cell) - src_buf) // 2
        actuals.append((state["memset_size"], out_units, new_pos))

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
