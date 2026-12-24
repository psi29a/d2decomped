#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b06f0: Fill 256-entry PKWARE explode decode table in reverse symbol order.

    cd tools/emu && .venv/bin/python pkware_fill_decode_table.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b06f0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B06F0
CALL_LIMIT = 50000

CLAIMS = (
    "forward_order_instead_of_reverse",
    "skip_zero_count_guard",
    "off_by_one_table_limit",
    "wrong_step_plus_one",
    "write_code_instead_of_index",
    "only_write_first_entry",
)


def model(count, lengths, codes, defect=None):
    out = [0xEE] * 256
    if count <= 0:
        if defect == "skip_zero_count_guard":
            out[0] = 0xFF
        return tuple(out)
    indices = range(count) if defect == "forward_order_instead_of_reverse" else range(count - 1, -1, -1)
    limit = 0xFF if defect == "off_by_one_table_limit" else 0x100
    for i in indices:
        step = (1 << (lengths[i] & 0x1F)) + (1 if defect == "wrong_step_plus_one" else 0)
        idx = codes[i] & 0xFF
        val = (codes[i] & 0xFF) if defect == "write_code_instead_of_index" else (i & 0xFF)
        while True:
            out[idx] = val
            if defect == "only_write_first_entry":
                break
            idx += step
            if idx >= limit:
                break
    return tuple(out)


def fixed_cases():
    return [
        (0, (), ()),
        (-1, (), ()),
        (2, (1, 1), (0, 1)),
        (2, (2, 2), (1, 1)),  # colliding codes test reverse vs forward priority
        (3, (2, 3, 4), (3, 7, 15)),  # hits index 0xFF
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(0, 16)
        lens = tuple(rng.randint(1, 8) for _ in range(n))
        cds = tuple(rng.randint(0, (1 << ln) - 1) for ln in lens)
        cases.append((n, lens, cds))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B06F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    len_buf = machine.alloc(256)
    code_buf = machine.alloc(256)
    out_buf = machine.alloc(256)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for n, lens, cds in cases:
        if lens:
            machine.mu.mem_write(len_buf, bytes(lens))
            machine.mu.mem_write(code_buf, bytes(cds))
        machine.mu.mem_write(out_buf, bytes([0xEE] * 256))
        machine.call(FUNC, n, len_buf, code_buf, out_buf, cdecl=True, limit=CALL_LIMIT)
        actuals.append(tuple(machine.read(out_buf, 256)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch"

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
