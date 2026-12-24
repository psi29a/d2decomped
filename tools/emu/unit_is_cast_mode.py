#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004d84c0: Predicate checking whether a player/monster unit is in cast mode.

    cd tools/emu && .venv/bin/python unit_is_cast_mode.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d84c0
"""

import argparse
import hashlib
import random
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
FUNC = 0x004D84C0
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_player_mode",
    "wrong_monster_mode",
    "swap_type_modes",
    "allow_type_2",
    "null_returns_one",
    "always_zero",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    has_unit, utype, mode = case
    if claim == "always_zero":
        return 0
    if not has_unit:
        return 1 if claim == "null_returns_one" else 0
    pmode = 0x0E if claim == "swap_type_modes" else (0x11 if claim == "wrong_player_mode" else 0x12)
    mmode = 0x12 if claim == "swap_type_modes" else (0x0F if claim == "wrong_monster_mode" else 0x0E)
    if utype == 0:
        return 1 if mode == pmode else 0
    if utype == 1:
        return 1 if mode == mmode else 0
    if utype == 2 and claim == "allow_type_2":
        return 1 if mode == 0x12 else 0
    return 0


def fixed_cases():
    return [
        (False, 0, 0x12),
        (True, 0, 0x12),
        (True, 0, 0x11),
        (True, 0, 0x0E),
        (True, 1, 0x0E),
        (True, 1, 0x0F),
        (True, 1, 0x12),
        (True, 2, 0x12),
        (True, 5, 0x0E),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.random() < 0.9,
            rng.choice((0, 1, 2, 3, 4, 5)),
            rng.choice((0, 1, 0x0D, 0x0E, 0x0F, 0x11, 0x12, 0x13)),
        ))
    return cases


def verify(machine, unit_ptr, case, claim=None):
    has_unit, utype, mode = case
    mu = machine.mu
    machine.w32(unit_ptr + 0, utype)
    machine.w32(unit_ptr + 0x10, mode)

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got = machine.call(FUNC, regs={"eax": unit_ptr if has_unit else 0}, limit=CALL_LIMIT)
    want = simulate(case, claim)
    diffs = []
    if got != want:
        diffs.append(f"ret={got} want {want} for {case}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, unit_ptr, cases, claim=None):
    for case in cases:
        verify(machine, unit_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004d84c0 (unit_is_cast_mode)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    unit_ptr = machine.alloc(0x40)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, unit_ptr, cases)
    print(f"FUN_004d84c0 (unit_is_cast_mode): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, unit_ptr, cases, claim=claim)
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
