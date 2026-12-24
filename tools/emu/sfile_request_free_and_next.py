#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041a2c0: Read next pointer from a Storm SFile request (or list head), release and free it.

    cd tools/emu && .venv/bin/python sfile_request_free_and_next.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041a2c0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041A2C0
FN_RELEASE = 0x0041A020
FN_SMEM_FREE = 0x00412650
TAG_ADDR = 0x007083F0
CALL_LIMIT = 20000

CLAIMS = (
    "no_null_fallback",
    "wrong_next_offset",
    "no_nonpos_clamp",
    "skip_release_call",
    "wrong_free_tag",
    "return_rec_not_next",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def model(list_ptr, rec_ptr, list_next, rec_next, rec_alt, defect=None):
    if rec_ptr == 0:
        if defect == "no_null_fallback":
            raw_next = 0
        else:
            raw_next = list_next
    else:
        raw_next = rec_alt if defect == "wrong_next_offset" else rec_next

    if defect == "no_nonpos_clamp":
        ret = raw_next & 0xFFFFFFFF
    else:
        ret = (raw_next & 0xFFFFFFFF) if s32(raw_next) > 0 else 0

    if defect == "return_rec_not_next":
        ret = rec_ptr & 0xFFFFFFFF

    calls = []
    if defect != "skip_release_call":
        calls.append(("release", rec_ptr & 0xFFFFFFFF))
    tag = (TAG_ADDR + 4) if defect == "wrong_free_tag" else TAG_ADDR
    calls.append(("free", rec_ptr & 0xFFFFFFFF, tag, 0xFFFFFFFE, 0))
    return (ret, tuple(calls))


def fixed_cases():
    return [
        (True, 0x00123456, 0x00234567, 0x00345678),
        (False, 0x00123456, 0x00234567, 0x00345678),
        (True, 0x00000000, 0x00000000, 0x00111111),
        (True, 0x80000000, 0xFFFFFFFF, 0x00222222),
        (False, 0x80000001, 0x00444444, 0x00555555),
        (False, 0x00000001, 0x7FFFFFFF, 0x00666666),
        (True, 0x00777777, 0x7FFFFFFF, 0x00000000),
        (True, 0x00777777, 0x80000000, 0x00123456),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        use_rec = rng.choice((True, False))
        list_next = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)))
        rec_next = rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, rng.getrandbits(32)))
        rec_alt = rng.getrandbits(32)
        cases.append((use_rec, list_next, rec_next, rec_alt))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41A2C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    log = []

    def h_release(e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        log.append(("release", ecx))
        return 0

    def h_free(e):
        log.append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    machine.hook(FN_RELEASE, h_release, 0)
    machine.hook(FN_SMEM_FREE, h_free, 4)

    list_buf = machine.alloc(0x20)
    rec_buf = machine.alloc(0x20)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    model_inputs = []
    for use_rec, list_next, rec_next, rec_alt in cases:
        log.clear()
        machine.w32(list_buf + 4, 0xAAAAAAAA)
        machine.w32(list_buf + 8, list_next & 0xFFFFFFFF)
        machine.w32(rec_buf + 0, rec_alt & 0xFFFFFFFF)
        machine.w32(rec_buf + 4, rec_next & 0xFFFFFFFF)
        rec_ptr = rec_buf if use_rec else 0
        eax = machine.call(FUNC, rec_ptr, ecx=list_buf, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(log)))
        model_inputs.append((list_buf, rec_ptr, list_next, rec_next, rec_alt))

    for idx, (inp, act) in enumerate(zip(model_inputs, actuals, strict=True)):
        exp = model(*inp)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*inp, defect=defect)
                for inp, act in zip(model_inputs, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
