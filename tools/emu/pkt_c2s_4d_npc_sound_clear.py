#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0054c690: Server handler for C->S packet 0x4d clearing NPC sound bit.

    cd tools/emu && .venv/bin/python pkt_c2s_4d_npc_sound_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0054c690
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0054C690
CLEAR_SOUND_BIT = 0x005724C0
G_DATA_TABLES = 0x00744304
LIMIT_OFF = 0xA80
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_expected_length",
    "wrong_length_error_code",
    "read_class_at_offset_0",
    "off_by_one_class_bound",
    "wrong_oob_error_code",
    "skip_callee_call",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(pkt_b0, class_id, length, limit_val, defect=None):
    want_len = 4 if defect == "wrong_expected_length" else 3
    if length != want_len:
        code = 2 if defect == "wrong_length_error_code" else 3
        return (code, ())
    cid = (pkt_b0 | ((class_id & 0xFF) << 8)) if defect == "read_class_at_offset_0" else class_id
    lim_s = s32(limit_val)
    in_bounds = (cid <= lim_s) if defect == "off_by_one_class_bound" else (cid < lim_s)
    if not in_bounds:
        code = 3 if defect == "wrong_oob_error_code" else 2
        return (code, ())
    events = () if defect == "skip_callee_call" else (("clear", cid),)
    return (0, events)


def fixed_cases():
    return [
        (0x4D, 5, 2, 10),
        (0x4D, 5, 4, 10),
        (0x4D, 10, 3, 10),
        (0x4D, 11, 3, 10),
        (0x4D, 0, 3, 0),
        (0x4D, 9, 3, 10),
        (0x4D, 0, 3, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        lim = rng.choice((0, 1, 5, 20, 734, 0xFFFFFFFF))
        cid = rng.choice((0, 1, 5, 19, 20, 733, 734, rng.randint(0, 0xFFFF)))
        cases.append((
            rng.choice((0x4D, 0x00, 0xFF)),
            cid,
            rng.choice((0, 2, 3, 3, 3, 4)),
            lim,
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x54C690)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    tables = machine.alloc(0xB00)
    pkt = machine.alloc(0x10)
    machine.w32(G_DATA_TABLES, tables)
    events = []

    def on_clear(e):
        events.append(("clear", e.arg(0)))
        return 0

    machine.hook(CLEAR_SOUND_BIT, on_clear, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for pkt_b0, cid, length, lim in cases:
        machine.mu.mem_write(pkt, struct.pack("<BH", pkt_b0 & 0xFF, cid & 0xFFFF))
        machine.w32(tables + LIMIT_OFF, lim)
        events.clear()
        eax = machine.call(FUNC, pkt, length, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(events)))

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
