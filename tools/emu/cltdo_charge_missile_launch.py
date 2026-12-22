#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004e3a30: Charge-up missile launcher.

    cd tools/emu && .venv/bin/python cltdo_charge_missile_launch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004e3a30
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004E3A30
TABLES_PTR = 0x00744304
PICK_FN = 0x004F21B0
MAKE_FN = 0x004C5420
CALL_LIMIT = 50000
SKILL_COUNT = 5
MISSILE_COUNT = 10

CLAIMS = (
    "allow_oob_skill",
    "allow_oob_missile",
    "wrong_flag_bit",
    "wrong_missile_arg",
    "return_raw_ptr",
    "swap_stack_args",
)


class CaseFailure(Exception):
    pass


def simulate(case, unit_ptr, skills_base, claim=None):
    has_unit, skill_id, level, init_c4, pick_ret, make_ret = case
    uptr = unit_ptr if has_unit else 0
    c4 = init_c4
    max_sk = SKILL_COUNT + 1 if claim == "allow_oob_skill" else SKILL_COUNT
    if not (0 <= skill_id < max_sk):
        return 0, c4, []
    row = skills_base + skill_id * 0x23C
    events = [("pick", uptr, row)]
    max_m = MISSILE_COUNT + 1 if claim == "allow_oob_missile" else MISSILE_COUNT
    if not (0 <= pick_ret < max_m):
        return 0, c4, events
    if has_unit:
        bit = 0x20 if claim == "wrong_flag_bit" else 0x40
        c4 = (c4 | bit) & 0xFFFFFFFF
    mid = (pick_ret + 1) if claim == "wrong_missile_arg" else pick_ret
    if claim == "swap_stack_args":
        events.append(("make", uptr, mid, level, skill_id))
    else:
        events.append(("make", uptr, mid, skill_id, level))
    ret = make_ret if claim == "return_raw_ptr" else (1 if make_ret != 0 else 0)
    return ret, c4, events


def fixed_cases():
    # (has_unit, skill_id, level, init_c4, pick_ret, make_ret)
    return [
        (True, -1, 5, 0x10, 2, 0x700010),
        (True, SKILL_COUNT, 5, 0x10, 2, 0x700010),
        (True, 1, 7, 0x10, -1, 0x700010),
        (True, 1, 7, 0x10, MISSILE_COUNT, 0x700010),
        (True, 2, 9, 0x05, 4, 0x700020),
        (True, 3, 11, 0x00, 6, 0),
        (False, 2, 4, 0x00, 3, 0x700030),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.random() > 0.15,
            rng.randint(-1, SKILL_COUNT + 1),
            rng.randint(1, 20),
            rng.randrange(0, 0x100),
            rng.randint(-1, MISSILE_COUNT + 1),
            rng.choice((0, 0x700010, 0x700040)),
        ))
    return cases


def verify(machine, state, unit_ptr, skills_base, case, claim=None):
    has_unit, skill_id, level, init_c4, pick_ret, make_ret = case
    mu = machine.mu
    mu.mem_write(unit_ptr + 0xC4, struct.pack("<I", init_c4))
    state["events"].clear()
    state["pick_ret"] = pick_ret & 0xFFFFFFFF
    state["make_ret"] = make_ret

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(
        FUNC,
        level,
        ecx=unit_ptr if has_unit else 0,
        edx=skill_id & 0xFFFFFFFF,
        limit=CALL_LIMIT,
    )

    got_c4 = struct.unpack("<I", mu.mem_read(unit_ptr + 0xC4, 4))[0]
    want_ret, want_c4, want_events = simulate(case, unit_ptr, skills_base, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret:#x} want {want_ret:#x}")
    if got_c4 != want_c4:
        diffs.append(f"c4={got_c4:#x} want {want_c4:#x}")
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


def run_suite(machine, state, unit_ptr, skills_base, cases, claim=None):
    for case in cases:
        verify(machine, state, unit_ptr, skills_base, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004e3a30 (cltdo_charge_missile_launch)")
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
    tables = machine.alloc(0xC00)
    skills_base = machine.alloc((SKILL_COUNT + 2) * 0x23C)
    unit_ptr = machine.alloc(0x100)

    mu.mem_write(TABLES_PTR, struct.pack("<I", tables))
    mu.mem_write(tables + 0xB6C, struct.pack("<I", MISSILE_COUNT))
    mu.mem_write(tables + 0xB98, struct.pack("<I", skills_base))
    mu.mem_write(tables + 0xBA0, struct.pack("<I", SKILL_COUNT))

    state = {"events": [], "pick_ret": 0, "make_ret": 0}

    def on_pick(e):
        state["events"].append(("pick", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EAX)))
        return state["pick_ret"]

    def on_make(e):
        state["events"].append((
            "make",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        return state["make_ret"]

    machine.hook(PICK_FN, on_pick, 0)
    machine.hook(MAKE_FN, on_make, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, unit_ptr, skills_base, cases)
    print(f"FUN_004e3a30 (cltdo_charge_missile_launch): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, unit_ptr, skills_base, cases, claim=claim)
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
