#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004e1970: DiabLight unit animation frame setup.

    cd tools/emu && .venv/bin/python diablight_set_unit_frame.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004e1970
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004E1970
TABLES_PTR = 0x00744304
SET_FRAME = 0x006212C0
CALL_LIMIT = 50000

MON_COUNT = 5
MS2_COUNT = 3

CLAIMS = (
    "wrong_nonmonster_frame",
    "wrong_nonmonster_48",
    "wrong_mode_byte",
    "wrong_e_frame_sub",
    "wrong_e_48_add",
    "wrong_other_44_sub",
)


class CaseFailure(Exception):
    pass


def simulate(case, unit_ptr, mon_to_ms2, ms2_vals, claim=None):
    utype, class_id, mode_byte, init44, init48 = case
    f44, f48 = init44, init48
    events = []
    if utype != 1:
        fr = 9 if claim == "wrong_nonmonster_frame" else 8
        events.append(("set_frame", unit_ptr, fr))
        f48 = 0x400 if claim == "wrong_nonmonster_48" else 0x500
        return f44, f48, events
    if class_id < 0 or class_id >= MON_COUNT:
        return f44, f48, events
    ms2_id = mon_to_ms2[class_id]
    if ms2_id < 0 or ms2_id >= MS2_COUNT:
        return f44, f48, events
    v = ms2_vals[ms2_id]
    target_mode = 0x0F if claim == "wrong_mode_byte" else 0x0E
    if mode_byte == target_mode:
        fr = v if claim == "wrong_e_frame_sub" else ((v - 1) & 0xFFFFFFFF)
        events.append(("set_frame", unit_ptr, fr))
        f48 = (v << 8) if claim == "wrong_e_48_add" else (((v + 1) << 8) & 0xFFFFFFFF)
    else:
        f44 = (v << 8) if claim == "wrong_other_44_sub" else (((v << 8) - 0x100) & 0xFFFFFFFF)
    return f44, f48, events


def fixed_cases():
    # (utype, class_id, mode_byte, init44, init48)
    return [
        (0, 0, 0x0E, 0x111, 0x222),
        (1, 0, 0x0E, 0x111, 0x222),
        (1, 1, 0x05, 0x111, 0x222),
        (1, 2, 0x0E, 0x333, 0x444),
        (1, 3, 0x0E, 0x555, 0x666),
        (1, -1, 0x0E, 0x777, 0x888),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.choice((0, 1, 1, 1, 2)),
            rng.randint(-1, MON_COUNT),
            rng.choice((0x0E, 0x0E, 0x0F, 0x00, 0x05)),
            rng.randrange(0, 0x10000),
            rng.randrange(0, 0x10000),
        ))
    return cases


def verify(machine, state, unit_ptr, skill_ptr, mon_to_ms2, ms2_vals, case, claim=None):
    utype, class_id, mode_byte, init44, init48 = case
    mu = machine.mu
    mu.mem_write(unit_ptr, bytes(0x60))
    mu.mem_write(unit_ptr + 0x00, struct.pack("<Ii", utype, class_id))
    mu.mem_write(unit_ptr + 0x44, struct.pack("<II", init44, init48))
    mu.mem_write(skill_ptr, bytes(0x20))
    mu.mem_write(skill_ptr + 0x11, bytes([mode_byte & 0xFF]))
    state["events"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=skill_ptr, edx=unit_ptr, limit=CALL_LIMIT)

    got44, got48 = struct.unpack("<II", mu.mem_read(unit_ptr + 0x44, 8))
    want44, want48, want_events = simulate(case, unit_ptr, mon_to_ms2, ms2_vals, claim)
    diffs = []
    if (got44, got48) != (want44, want48):
        diffs.append(f"fields=({got44:#x},{got48:#x}) want ({want44:#x},{want48:#x})")
    if state["events"] != want_events:
        diffs.append(f"events={state['events']} want {want_events}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, unit_ptr, skill_ptr, mon_to_ms2, ms2_vals, cases, claim=None):
    for case in cases:
        verify(machine, state, unit_ptr, skill_ptr, mon_to_ms2, ms2_vals, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004e1970 (diablight_set_unit_frame)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    mu = machine.mu
    tables = machine.alloc(0xB00)
    monstats = machine.alloc(MON_COUNT * 0x1A8)
    ms2_base = machine.alloc(MS2_COUNT * 0x134)
    unit_ptr = machine.alloc(0x60)
    skill_ptr = machine.alloc(0x20)

    mon_to_ms2 = [0, 1, 2, -1, 99]
    for i, m2 in enumerate(mon_to_ms2):
        mu.mem_write(monstats + i * 0x1A8 + 0x18, struct.pack("<h", m2))

    ms2_vals = [12, 20, 7]
    for i, val in enumerate(ms2_vals):
        mu.mem_write(ms2_base + i * 0x134 + 0x109, bytes([val]))

    mu.mem_write(TABLES_PTR, struct.pack("<I", tables))
    mu.mem_write(tables + 0xA78, struct.pack("<I", monstats))
    mu.mem_write(tables + 0xA80, struct.pack("<I", MON_COUNT))
    mu.mem_write(tables + 0xA90, struct.pack("<I", ms2_base))
    mu.mem_write(tables + 0xA98, struct.pack("<I", MS2_COUNT))

    state = {"events": []}

    def on_set_frame(e):
        state["events"].append(("set_frame", e.arg(0), e.arg(1)))
        return 0

    machine.hook(SET_FRAME, on_set_frame, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, unit_ptr, skill_ptr, mon_to_ms2, ms2_vals, cases)
    print(f"FUN_004e1970 (diablight_set_unit_frame): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, unit_ptr, skill_ptr, mon_to_ms2, ms2_vals, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
