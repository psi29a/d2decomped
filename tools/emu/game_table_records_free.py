#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044fd80: Destroy each 0x1df4-byte game-table record via FUN_0044f820 and free the array.

    cd tools/emu && .venv/bin/python game_table_records_free.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044fd80
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044FD80
FN_REC_DTOR = 0x0044F820
FN_SMEM_FREE = 0x00412650
TAG_ADDR = 0x0070F56C
STRIDE = 0x1DF4
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_record_stride",
    "off_by_one_count",
    "skip_record_dtor",
    "free_null_records",
    "skip_free_records",
    "wrong_free_tag",
)


def model(count, records_ptr, defect=None):
    calls = []
    stride = (STRIDE + 4) if defect == "wrong_record_stride" else STRIDE
    n = max(0, count - 1) if defect == "off_by_one_count" else count
    if defect != "skip_record_dtor":
        for i in range(n):
            calls.append(("dtor", (records_ptr + i * stride) & 0xFFFFFFFF))
    should_free = (
        True
        if defect == "free_null_records"
        else False
        if defect == "skip_free_records"
        else (records_ptr != 0)
    )
    if should_free:
        tag = (TAG_ADDR + 4) if defect == "wrong_free_tag" else TAG_ADDR
        calls.append(("free", records_ptr & 0xFFFFFFFF, tag, 0xFFFFFFFE, 0))
    return tuple(calls)


def fixed_cases():
    return [
        (0, 0x00000000),
        (0, 0x20000000),
        (1, 0x20001000),
        (2, 0x20002000),
        (5, 0x20003000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(0, 6)
        ptr = 0 if (n == 0 and rng.random() < 0.5) else (rng.randint(1, 0x7FFF) << 12)
        cases.append((n, ptr))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44FD80)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    log = []

    def h_dtor(e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        log.append(("dtor", ecx))
        return 0

    def h_free(e):
        log.append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    machine.hook(FN_REC_DTOR, h_dtor, 0)
    machine.hook(FN_SMEM_FREE, h_free, 4)

    arr_buf = machine.alloc(0x20)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for n, ptr in cases:
        log.clear()
        machine.w32(arr_buf + 4, n & 0xFFFFFFFF)
        machine.w32(arr_buf + 8, ptr & 0xFFFFFFFF)
        machine.call(FUNC, ecx=arr_buf, limit=CALL_LIMIT)
        actuals.append(tuple(log))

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
