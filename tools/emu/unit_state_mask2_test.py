#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00639e90: Test a state bit in a unit's secondary state bitmask.

    cd tools/emu && .venv/bin/python unit_state_mask2_test.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00639e90
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00639E90
GET_MASK2 = 0x00625BE0
SGPT_ADDR = 0x00744304
STATES_COUNT_OFF = 0xC4
CALL_LIMIT = 20000

CLAIMS = (
    "allow_negative_state",
    "off_by_one_upper_bound",
    "ignore_null_mask_ptr",
    "wrong_word_shift",
    "wrong_bit_mask",
    "return_boolean_one",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(unit, state_id, states_count, has_mask, words, defect=None):
    sid = s32(state_id)
    cnt = s32(states_count)
    if sid < 0 and defect != "allow_negative_state":
        return (0, None)
    if defect == "off_by_one_upper_bound":
        if sid > cnt:
            return (0, None)
    else:
        if sid >= cnt:
            return (0, None)
    if not has_mask:
        return (1 if defect == "ignore_null_mask_ptr" else 0, unit)
    w_idx = (sid >> 4) if defect == "wrong_word_shift" else (sid >> 5)
    b_idx = (sid & 0x0F) if defect == "wrong_bit_mask" else (sid & 0x1F)
    w = words[w_idx] if 0 <= w_idx < len(words) else 0
    val = w & (1 << b_idx)
    if defect == "return_boolean_one":
        val = 1 if val != 0 else 0
    return (val & 0xFFFFFFFF, unit)


def fixed_cases():
    w_all = (0xFFFFFFFF,) * 8
    w_alt = (0x00010002, 0x80000001, 0x00000004, 0, 0, 0, 0, 0)
    return [
        (0x1000, -1, 180, True, w_all),
        (0x1000, 180, 180, True, w_all),
        (0x1000, 5, 180, False, w_all),
        (0x1000, 16, 180, True, w_alt),
        (0x1000, 32, 180, True, w_alt),
        (0x1000, 63, 180, True, w_alt),
        (0x1000, 1, 180, True, w_alt),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        unit = rng.getrandbits(32)
        cnt = rng.randint(32, 224)
        sid = rng.choice([-1, 0, cnt - 1, cnt, rng.randint(0, cnt)])
        has_mask = rng.random() < 0.85
        words = tuple(rng.getrandbits(32) for _ in range(8))
        cases.append((unit, sid, cnt, has_mask, words))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x639E90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    sgpt = machine.alloc(0x100)
    mask_buf = machine.alloc(0x40)
    machine.w32(SGPT_ADDR, sgpt)
    state = {"ret": 0, "arg": None}

    def h_get_mask2(e):
        state["arg"] = e.arg(0)
        return state["ret"]

    machine.hook(GET_MASK2, h_get_mask2, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for unit, sid, cnt, has_mask, words in cases:
        machine.w32(sgpt + STATES_COUNT_OFF, cnt)
        machine.mu.mem_write(mask_buf, struct.pack("<8I", *words))
        state["ret"] = mask_buf if has_mask else 0
        state["arg"] = None
        eax = machine.call(FUNC, unit, sid & 0xFFFFFFFF, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["arg"]))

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
