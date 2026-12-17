# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c5420 (missile_make_default_point) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_make_default_point.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c5420

FUN_004c5420 makes a missile at the unit's resolved default point. ECX the unit, EDX the
missile id, stack the skill and the level (RET 0x8). It calls the default-offset resolver
`FUN_004c52e0` (unit, EDX &x-out, stack &y-out; `RET 0x4`), then requires a nonzero answer and
nonzero x and y; a failure answers 0 with the maker uncalled. With both offsets resolved it
calls the missile maker `FUN_004cdba0` (ECX unit, EDX missile id, stack x, y, skill, level;
`RET 0x10`, collision.md "Missile makers") and returns its answer untagged — the maker's zero
and the failure paths both answer 0 but differ in the call log. XrefsTo 2026-12-17: sixteen
call sites in fourteen functions, among them d2d_throne_entry_check, d2d_skill_client_start,
d2d_client_skill_missile_short, FUN_004c7e10, FUN_004e24d0, FUN_004e2a40, FUN_004e2b30,
FUN_004e2c20 (two sites), FUN_004e3a30, FUN_004f1370, FUN_004f16f0, FUN_004f34d0,
FUN_004aff60 and FUN_004c6030 / FUN_004c60a0.

Both callees are hooked, so this test supplies the resolver's answer, the x and y it writes
and the maker's answer. Observations are the returned EAX, the ordered hook log (the resolver's
ECX and answer, the maker's six arguments) and the kept registers EBX/ESI/EDI. Fixed cases
cover the happy path, the resolver answering zero, a zero x, a zero y, both zero, a maker that
answers 0 and zero skill and level; each planted defect diverges on at least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C5420
RESOLVE = 0x4C52E0           # FUN_004c52e0(unit, EDX &x-out, stack &y-out): RET 0x4
MAKE = 0x4CDBA0              # FUN_004cdba0(unit, missile id, x, y, skill, level): RET 0x10
LIMIT = 2000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one scripted case against the two hooked callees."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.spec = None
        machine.hook(RESOLVE, self.on_resolve, 1)
        machine.hook(MAKE, self.on_make, 4)

    def on_resolve(self, e):
        self.machine.w32(e.mu.reg_read(UC_X86_REG_EDX), self.spec["x"] & 0xFFFFFFFF)
        self.machine.w32(e.arg(0), self.spec["y"] & 0xFFFFFFFF)
        self.log.append(("resolve", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                         self.spec["resolve_answer"] & 0xFFFFFFFF))
        return self.spec["resolve_answer"] & 0xFFFFFFFF

    def on_make(self, e):
        self.log.append(("make", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                         e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                         e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF,
                         e.arg(2) & 0xFFFFFFFF, e.arg(3) & 0xFFFFFFFF))
        return self.spec["make_answer"] & 0xFFFFFFFF


def build(machine, spec):
    """Script one case: nothing to place; the unit and the missile id are plain values."""
    return {"unit": spec["unit"] & 0xFFFFFFFF, "missile": spec["missile"] & 0xFFFFFFFF,
            "x": spec["x"] & 0xFFFFFFFF, "y": spec["y"] & 0xFFFFFFFF,
            "skill": spec["skill"] & 0xFFFFFFFF, "level": spec["level"] & 0xFFFFFFFF,
            "resolve_answer": spec["resolve_answer"] & 0xFFFFFFFF,
            "make_answer": spec["make_answer"] & 0xFFFFFFFF}


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case. Returns (eax, log)."""
    log = []
    resolve_ecx = case["missile"] if mutation == "resolve_arg_is_missile_id" else case["unit"]
    log.append(("resolve", resolve_ecx, case["resolve_answer"]))
    answer = 1 if mutation == "resolve_answer_ignored" else case["resolve_answer"]
    if mutation == "zero_check_before_resolve":
        return (0, log)
    if answer == 0:
        if mutation == "fail_path_calls_make":
            log.append(("make", case["unit"], case["missile"], case["x"], case["y"],
                        case["skill"], case["level"]))
        return (0, log)
    x, y = case["x"], case["y"]
    if x == 0 and mutation != "x_zero_check_dropped":
        return (0, log)
    if y == 0 and mutation != "y_zero_check_dropped":
        return (0, log)
    if mutation == "xy_swapped":
        x, y = y, x
    m_ecx, m_edx = case["unit"], case["missile"]
    if mutation == "missile_id_unit_swapped":
        m_ecx, m_edx = m_edx, m_ecx
    skill, level = case["skill"], case["level"]
    if mutation == "skill_level_swapped":
        skill, level = level, skill
    if mutation == "stack_args_dropped":
        skill = level = 0
    log.append(("make", m_ecx, m_edx, x, y, skill, level))
    eax = 0 if mutation == "make_answer_zeroed" else case["make_answer"]
    return (eax, log)


def check(rig, case, mutation=None):
    want = predict(case, mutation)
    machine = rig.machine
    rig.log = []
    rig.spec = case
    eax = machine.call(ADDR, case["skill"], case["level"], ecx=case["unit"], edx=case["missile"],
                       limit=LIMIT, regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, list(rig.log))
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got {machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    if got[0] != want[0]:
        diffs.append(f"eax: got {got[0]:#010x}, model says {want[0]:#010x}")
    if got[1] != want[1]:
        diffs.append(f"calls: got {got[1]}, model says {want[1]}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: happy path, resolver zero, zero x, zero y, both zero, a zero maker answer,
# zero skill and level.
FIXED_CASES = [
    {"unit": 0x00510000, "missile": 0x12, "x": 0x100, "y": 0x200, "skill": 3, "level": 7,
     "resolve_answer": 1, "make_answer": 0xC0010000},
    {"unit": 0x00510000, "missile": 0x12, "x": 0x100, "y": 0x200, "skill": 3, "level": 7,
     "resolve_answer": 0, "make_answer": 0xC0010000},
    {"unit": 0x00520000, "missile": 0x33, "x": 0, "y": 0x200, "skill": 0, "level": 1,
     "resolve_answer": 1, "make_answer": 0xBEEF0000},
    {"unit": 0x00520000, "missile": 0x33, "x": 0x100, "y": 0, "skill": 2, "level": 0,
     "resolve_answer": 1, "make_answer": 0xBEEF0000},
    {"unit": 0x00530000, "missile": 0x44, "x": 0, "y": 0, "skill": 5, "level": 5,
     "resolve_answer": 1, "make_answer": 0xFADE0000},
    {"unit": 0x00530000, "missile": 0x44, "x": 0x40, "y": 0x80, "skill": 1, "level": 2,
     "resolve_answer": 1, "make_answer": 0},
    {"unit": 0x00540000, "missile": 0x55, "x": 0xFFFFFFF0, "y": 1, "skill": 0, "level": 0,
     "resolve_answer": 1, "make_answer": 0xfeed0000},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("resolve_answer_ignored", "a zero resolver answer still runs the missile maker"),
    ("zero_check_before_resolve", "the x and y zero checks run against the values before the resolver wrote them"),
    ("x_zero_check_dropped", "a zero x still runs the missile maker"),
    ("y_zero_check_dropped", "a zero y still runs the missile maker"),
    ("xy_swapped", "the maker gets y as x and x as y"),
    ("skill_level_swapped", "the maker gets the level as the skill and the skill as the level"),
    ("missile_id_unit_swapped", "the maker gets the missile id in ECX and the unit in EDX"),
    ("resolve_arg_is_missile_id", "the resolver gets the missile id instead of the unit"),
    ("make_answer_zeroed", "the function answers 0 even when the maker answered a missile"),
    ("fail_path_calls_make", "the failure paths still run the missile maker"),
    ("stack_args_dropped", "the maker gets skill 0 and level 0 instead of the stack words"),
]


def random_case(rng):
    return {"unit": rng.choice((0x00510000, rng.randrange(0x10000, 0x700000) | 1)),
            "missile": rng.randrange(0, 0x100),
            "x": rng.choice((0, rng.randrange(0, 0x10000))),
            "y": rng.choice((0, rng.randrange(0, 0x10000))),
            "skill": rng.randrange(0, 10),
            "level": rng.randrange(0, 20),
            "resolve_answer": rng.choice((0, 1, rng.randrange(0, 0x1_0000_0000))),
            "make_answer": rng.choice((0, rng.randrange(0x10000, 0x70000000) | 1))}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    rig = Rig(machine)
    for case_index, spec in enumerate(cases):
        case = build(machine, spec)
        try:
            check(rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build(machine, spec)
            try:
                check(rig, case, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()