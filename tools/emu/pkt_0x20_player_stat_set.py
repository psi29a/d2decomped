#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045d880: S->C packet 0x20 handler (set player stat and notify).

    cd tools/emu && .venv/bin/python pkt_0x20_player_stat_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045d880
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045D880
CLIENT_UNIT_FIND = 0x00463990
STAT_SET = 0x00627260
STAT_NOTIFY = 0x0045D4B0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_unit_type",
    "skip_null_unit_guard",
    "sign_extend_stat",
    "wrong_stat_set_layer",
    "skip_stat_set",
    "skip_stat_notify",
)


def s8_to_u32(b):
    return (b - 0x100) & 0xFFFFFFFF if (b & 0x80) else b


def model(unit_id, stat_u8, val, unit_ptr, defect=None):
    utype = 1 if defect == "wrong_unit_type" else 0
    events = [("find", unit_id & 0xFFFFFFFF, utype)]
    if unit_ptr == 0 and defect != "skip_null_unit_guard":
        return tuple(events)
    stat = s8_to_u32(stat_u8) if defect == "sign_extend_stat" else (stat_u8 & 0xFF)
    layer = 1 if defect == "wrong_stat_set_layer" else 0
    if defect != "skip_stat_set":
        events.append(("stat_set", unit_ptr, stat, val & 0xFFFFFFFF, layer))
    if defect != "skip_stat_notify":
        events.append(("notify", stat, val & 0xFFFFFFFF))
    return tuple(events)


def fixed_cases():
    return [
        (0x11223344, 0x00, 0x00000001, 0),
        (0x11223344, 0x07, 0x00000064, 0x1000),
        (0xAABBCCDD, 0x80, 0xDEADBEEF, 0x2000),
        (0x00000001, 0xFF, 0x00000000, 0x3000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.randrange(256),
            rng.getrandbits(32),
            0 if rng.randrange(4) == 0 else (0x1000 + rng.randrange(16) * 0x10),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45D880)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt = machine.alloc(0x20)
    state = {"events": [], "unit_ptr": 0}

    def on_find(e):
        state["events"].append((
            "find",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return state["unit_ptr"]

    def on_stat_set(e):
        state["events"].append(("stat_set", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_notify(e):
        state["events"].append((
            "notify",
            e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF,
            e.arg(0),
        ))
        return 0

    machine.hook(CLIENT_UNIT_FIND, on_find, 0)
    machine.hook(STAT_SET, on_stat_set, 4)
    machine.hook(STAT_NOTIFY, on_notify, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for unit_id, stat_u8, val, unit_ptr in cases:
        buf = struct.pack("<BIBI", 0x20, unit_id & 0xFFFFFFFF, stat_u8 & 0xFF, val & 0xFFFFFFFF)
        machine.mu.mem_write(pkt, buf)
        state["events"].clear()
        state["unit_ptr"] = unit_ptr
        machine.call(FUNC, 0, ecx=pkt, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
