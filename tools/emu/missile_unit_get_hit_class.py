#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0064a5a0: Return uint8 Missiles.txt HitClass at +0x94 of a missile unit's txt record.

    cd tools/emu && .venv/bin/python missile_unit_get_hit_class.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064a5a0
"""

import argparse
import hashlib
import random
import sys
from pathlib import Path

import emu

if not __debug__:
    sys.exit("missile_unit_get_hit_class.py requires assertions; do not use python -O")

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0064A5A0
G_SGPT = 0x00744304
REC_STRIDE = 0x1A4
FIELD_OFF = 0x94
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_unit_type",
    "allow_negative_txt_id",
    "off_by_one_upper_bound",
    "wrong_record_stride",
    "wrong_field_offset",
    "sign_extend_byte",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    return [
        (False, 3, 0, 4, 0x01, 0x22, 0x33),
        (True, 3, 0, 4, 0x80, 0x11, 0x22),
        (True, 3, 3, 4, 0xFF, 0x44, 0x55),
        (True, 2, 0, 4, 0x7F, 0x11, 0x22),
        (True, 3, -1, 4, 0x55, 0x66, 0x77),
        (True, 3, 4, 4, 0xAA, 0xBB, 0xCC),
        (True, 3, 0, 0, 0x99, 0x10, 0x20),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        has_unit = rng.random() > 0.1
        utype = rng.choice((0, 1, 2, 3, 3, 3, 4))
        nrec = rng.randint(1, 6)
        txt_id = rng.choice((-2, -1, 0, 1, nrec - 1, nrec, nrec + 1))
        val = rng.randint(0, 255)
        alt_off = rng.randint(0, 255)
        alt_stride = rng.randint(0, 255)
        out.append((has_unit, utype, txt_id, nrec, val, alt_off, alt_stride))
    return out


def model(has_unit, utype, txt_id, nrec, val, alt_off, alt_stride, defect=None):
    if not has_unit:
        return 0
    want_type = 2 if defect == "wrong_unit_type" else 3
    if utype != want_type:
        return 0
    tid = s32(txt_id)
    if defect != "allow_negative_txt_id" and tid < 0:
        return 0
    if defect == "allow_negative_txt_id" and tid < 0:
        return 1
    out_of_bounds = (tid > nrec) if defect == "off_by_one_upper_bound" else (tid >= nrec)
    if out_of_bounds:
        return 0
    if defect == "wrong_record_stride" and tid > 0:
        b = alt_stride & 0xFF
    elif defect == "wrong_field_offset":
        b = alt_off & 0xFF
    else:
        b = val & 0xFF
    if defect == "sign_extend_byte" and (b & 0x80):
        return (b | 0xFFFFFF00) & 0xFFFFFFFF
    return b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x64A5A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit_buf = machine.alloc(0x20)
    sgpt_buf = machine.alloc(0xC00)
    rec_buf = machine.alloc(10 * REC_STRIDE)
    machine.w32(G_SGPT, sgpt_buf)
    machine.w32(sgpt_buf + 0xB64, rec_buf)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, utype, txt_id, nrec, val, alt_off, alt_stride in cases:
        machine.w32(sgpt_buf + 0xB6C, nrec)
        if has_unit:
            machine.w32(unit_buf, utype)
            machine.w32(unit_buf + 4, txt_id & 0xFFFFFFFF)
        if 0 <= txt_id <= nrec + 1 and txt_id < 9:
            base = rec_buf + txt_id * REC_STRIDE
            machine.mu.mem_write(base + FIELD_OFF, bytes([val & 0xFF]))
            machine.mu.mem_write(base + FIELD_OFF + 1, bytes([alt_off & 0xFF]))
            if txt_id > 0:
                bad_base = rec_buf + txt_id * (REC_STRIDE - 4)
                machine.mu.mem_write(bad_base + FIELD_OFF, bytes([alt_stride & 0xFF]))
        uarg = unit_buf if has_unit else 0
        ret = machine.call(FUNC, uarg, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append(ret)
        exp = model(has_unit, utype, txt_id, nrec, val, alt_off, alt_stride)
        assert ret == exp, f"mismatch {(has_unit, utype, txt_id, nrec, val)}: got {ret:#x}, exp {exp:#x}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
