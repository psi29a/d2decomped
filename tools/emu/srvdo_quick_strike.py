#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005cbfc7 (srvdo_quick_strike): the branch body of the srvdo 92 handler.

    cd tools/emu && .venv/bin/python srvdo_quick_strike.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x5cbf90 0x5cc060`, 2026-12-17) is: `FUN_005cbf90`
is the srvdofunc 92 handler (the dispatch table at `0x7322b0` slot 92, read
through the emulator; `components/game/ai.cpp:2644` ties it to Quick Strike)
and `FUN_005cbfc7` is the branch its guards jump into — the one xref to the
branch is the `JNZ` at `0x5cbfbb`, so the branch has no independent entry
(skills-frontier.md). The parent takes ECX the game context, EDX the unit and
two stack words (the skill id and a level), `ret 8`. Its guards: a negative
id, an id at or above the count at `[[0x744304]+0xba0]`, or a null row
(`base + id × 0x23c` at `+0xb98`) answer 0. The branch gets the target unit
(`FUN_00553540`, ECX the context, EDX the unit; 0 answers 0), runs
`FUN_0057d4f0(context, unit, target, 0)` and `FUN_0057c9f0(context, unit,
target)` (combat.md: the pair drop, unlinking each node first), reads the
signed short at the row's `+0x48` and, when it is negative and the unit's
first word is 1, replaces it with `FUN_0063e6b0(context, unit, unit, 1)`
(council-s1.md: the mode's missile-field selector). The value is checked
against the limit at `+0xb6c` (the `strike_approach_gate` pattern), then
`FUN_0056ecb0(context, value, unit, skill, level, 0, 0, 0, 1)` fires the
missile and the handler answers 1; each failed gate answers 0. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5cbf90 0x5cc060 /tmp/d.txt

# gaps-runs: 005cbfc7

The oracle runs the real parent so the branch executes with its genuine
inherited frame, and hooks the five callees as recorders: the unit getter
answers the case's fake target, the pair helpers and the missile answer 0,
the selector answers the case's fallback. Each case checks the ordered
events, EAX, the register picture at the `ret` (the branch's push/pop
shuffle: EBX the entry ECX, EDI the unit argument — the parent had already
overwritten ESI with it — and ESI the entry EBX; the guard path restores
the entry EDI/ESI instead), ESP (the `ret 8` balance) and
EIP == RET_MAGIC. Fixed cases cover a plain success, a negative id, an id at
the count, a null row base, a null target, a negative short with a type-2
unit and with a null unit, the type-1 fallback answering and answering
below zero, a value at the limit and one below it, a null unit argument with
a non-negative short, the last row and a zero short. Twenty-seven planted
bugs are checked: the unit call dropped, answering 0 and its arguments
swapped; the pair helpers dropped, their flags and their contexts wrong; the
row short read at +0x4a, read unsigned and read from row 0; the fallback
skipped, called for any type, its second word wrong and its answer ignored;
the limit check dropped, off by one and read from +0xb68; the missile call
dropped, its words wrong, its context wrong and its value the row's short;
the two guard checks dropped; the epilogue shuffle wrong; EAX wrong and the
`ret` word off.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "unit_call_dropped",
    "unit_returns_zero",
    "unit_args_swapped",
    "apply_dropped",
    "apply_args_wrong",
    "apply_ctx_wrong",
    "unlink_dropped",
    "unlink_args_wrong",
    "row_offset_wrong",
    "row_unsigned",
    "row_base_ignored",
    "fallback_skipped",
    "fallback_type_check_wrong",
    "fallback_args_wrong",
    "fallback_ignored",
    "limit_check_dropped",
    "limit_off_by_one",
    "limit_field_wrong",
    "missile_dropped",
    "missile_args_wrong",
    "missile_ctx_wrong",
    "missile_value_wrong",
    "count_guard_dropped",
    "negative_guard_dropped",
    "epilogue_shuffle_wrong",
    "eax_wrong",
    "ret_word_wrong",
)

FUNC = 0x5CBF90                  # the parent; the branch runs inside its frame
BRANCH = 0x5CBFC7                # the branch body the queue item names
NAME = "srvdo_quick_strike"
GET_UNIT = 0x553540              # FUN_00553540 (ECX context, EDX unit) -> target
APPLY = 0x57D4F0                 # FUN_0057d4f0 (ECX, EDX, stack target, 0), ret 8
UNLINK = 0x57C9F0                # FUN_0057c9f0 (ECX, EDX, stack target), ret 4
SELECT = 0x63E6B0                # FUN_0063e6b0 (ECX, EDX, stack unit, 1), ret 8
MISSILE = 0x56ECB0               # FUN_0056ecb0 (ECX, EDX value, 8 stack words), ret 0x20
TABLE_GLOBAL = 0x744304          # the srvdo table pointer the parent loads
BASE_OFF = 0xB98                 # the row base
COUNT_OFF = 0xBA0                # the row count
LIMIT_OFF = 0xB6C                # the missile-value limit (strike_approach_gate's)
LIMIT_FIELD_OFF = 0xB68          # the word before the limit, for a planted bug
ROW_SIZE = 0x23C                 # one Skills row
ROW_SHORT_OFF = 0x48             # the signed short the branch reads
ROW0_SHORT = 1                   # row 0's short, so a wrong-row read differs
ADJ_SHORT = 0                    # the word at the case row's +0x4a, zeroed at reset
E_BX = 0x00B10001                # the entry EBX, ESI and EDI the push/pop must shuffle
E_ESI = 0x00E50002
E_EDI = 0x00D70003
ROWS = 24                        # the fake table holds at most this many rows
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def entry_stack():
    """The ESP machine.call starts the function at (before its argument words)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def simulate(world, case, claim=None):
    """The ordered events, EAX and the register picture a run should leave; a
    claim bends the model, the hooks keep recording reality."""
    C, U, T = world.context, case.unit_arg, world.table
    events = []

    def guard_fail():
        regs = {"EBX": E_BX, "ECX": C, "EDX": U, "ESI": E_ESI, "EDI": E_EDI, "EBP": 0}
        return events, 0, regs

    def branch_fail(ecx, edx):
        # the parent set ESI = EDX before the branch, so the saved EDI slot holds U
        regs = {"EBX": C, "ECX": ecx, "EDX": edx, "ESI": E_BX, "EDI": U, "EBP": 0}
        if claim == "epilogue_shuffle_wrong":
            regs["EDI"] = E_EDI
        return events, 0, regs

    skill = case.skill_id
    if skill < 0 and claim != "negative_guard_dropped":
        return guard_fail()
    if skill >= case.count and claim != "count_guard_dropped":
        return guard_fail()
    if case.base_zero and skill == 0:          # the row resolves to null (the JNZ)
        return guard_fail()

    unit = 0 if claim == "unit_returns_zero" else case.unit_ret
    if claim != "unit_call_dropped":
        events.append(("unit", U, C) if claim == "unit_args_swapped" else ("unit", C, U))
    if unit == 0:
        return branch_fail(C, U)

    if claim != "apply_dropped":
        if claim == "apply_ctx_wrong":
            events.append(("apply", 0, U, unit, 0))
        elif claim == "apply_args_wrong":
            events.append(("apply", C, U, unit, 1))
        else:
            events.append(("apply", C, U, unit, 0))
    if claim != "unlink_dropped":
        events.append(("unlink", C, 0, unit) if claim == "unlink_args_wrong"
                     else ("unlink", C, U, unit))

    value = case.row_short
    if claim == "row_offset_wrong":
        value = ADJ_SHORT
    elif claim == "row_unsigned":
        value = case.row_short & 0xFFFF
    elif claim == "row_base_ignored":
        value = ROW0_SHORT
    if value < 0:
        if U != 0 and (case.unit_type == 1 or claim == "fallback_type_check_wrong"):
            if claim != "fallback_skipped":
                events.append(("select", C, U, U, 2) if claim == "fallback_args_wrong"
                             else ("select", C, U, U, 1))
                if claim != "fallback_ignored":
                    value = case.fallback
        if value < 0:
            return branch_fail(C, U)

    limit = case.limit_b68 if claim == "limit_field_wrong" else case.limit
    if claim != "limit_check_dropped":
        at_or_over = value > limit if claim == "limit_off_by_one" else value >= limit
        if at_or_over:
            return branch_fail(T, U)

    words = (U, skill, case.level, 0, 0, 0, 0, 1)
    if claim == "missile_args_wrong":
        words = (U, skill, case.level, 0, 0, 0, 1)
    fired = case.row_short if claim == "missile_value_wrong" else value
    if claim != "missile_dropped":
        events.append(("missile", 0 if claim == "missile_ctx_wrong" else C, fired, *words))
    regs = {"EBX": C, "ECX": C, "EDX": fired, "ESI": E_BX, "EDI": U, "EBP": 0}
    if claim == "epilogue_shuffle_wrong":
        regs["EDI"] = E_EDI
    return events, 0 if claim == "eax_wrong" else 1, regs


class World:
    """The rig: the five callees hooked as recorders, one context, one unit,
    one row buffer and one fake table at the global the parent loads."""

    def __init__(self, machine):
        self.machine = machine
        self.context = machine.alloc(0x40)
        self.unit = machine.alloc(0x20)
        self.rows = machine.alloc(ROWS * ROW_SIZE + 0x10)
        self.table = machine.alloc(0xC00)
        self.fakes = [machine.alloc(0x20) for _ in range(4)]
        machine.w32(TABLE_GLOBAL, self.table)
        m = machine
        m.hook(GET_UNIT, self.on_unit, 0)
        m.hook(APPLY, self.on_apply, 2)
        m.hook(UNLINK, self.on_unlink, 1)
        m.hook(SELECT, self.on_select, 2)
        m.hook(MISSILE, self.on_missile, 8)

    def reset(self, case):
        self.events = []
        self.case = case
        m = self.machine
        base = 0 if case.base_zero else self.rows
        m.w32(self.table + BASE_OFF, base)
        m.w32(self.table + COUNT_OFF, case.count)
        m.w32(self.table + LIMIT_OFF, case.limit)
        m.w32(self.table + LIMIT_FIELD_OFF, case.limit_b68)
        if case.unit_arg:
            m.mu.mem_write(case.unit_arg, struct.pack("<I", case.unit_type))
        m.mu.mem_write(self.rows + ROW_SHORT_OFF, struct.pack("<H", ROW0_SHORT))
        if not case.base_zero and 0 <= case.skill_id < case.count:
            row = self.rows + case.skill_id * ROW_SIZE
            m.mu.mem_write(row + ROW_SHORT_OFF, struct.pack("<h", case.row_short))
            m.mu.mem_write(row + ROW_SHORT_OFF + 2, struct.pack("<H", ADJ_SHORT))

    def on_unit(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        dx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("unit", cx, dx))
        return self.case.unit_ret

    def on_apply(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        dx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        a0, a1 = _u32(m.arg(0)), _u32(m.arg(1))
        self.events.append(("apply", cx, dx, a0, a1))
        return 0

    def on_unlink(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        dx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("unlink", cx, dx, _u32(m.arg(0))))
        return 0

    def on_select(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        dx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("select", cx, dx, _u32(m.arg(0)), _u32(m.arg(1))))
        return self.case.fallback & 0xFFFFFFFF

    def on_missile(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        dx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        words = tuple(_u32(m.arg(i)) for i in range(8))
        self.events.append(("missile", cx, dx, *words))
        return 0


class Case:
    """One call: the skill id and level the parent gets, the fake table's
    fields, the row's short, the unit's type word and what the hooks answer."""

    def __init__(self, skill_id, level, count, limit, limit_b68, row_short,
                 unit_type, unit_arg, unit_ret, fallback, base_zero):
        self.skill_id = skill_id
        self.level = level
        self.count = count
        self.limit = limit
        self.limit_b68 = limit_b68
        self.row_short = row_short
        self.unit_type = unit_type
        self.unit_arg = unit_arg        # EDX at the parent's entry (0 skips the fallback)
        self.unit_ret = unit_ret        # what FUN_00553540 answers
        self.fallback = fallback
        self.base_zero = base_zero


def show(events):
    return "[" + ", ".join("(" + ", ".join(v if isinstance(v, str) else f"{v:#x}"
                                           for v in event) + ")"
                           for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_eax, want_regs = simulate(world, case, claim)
    diffs = []
    answer = machine.call(FUNC, case.skill_id & 0xFFFFFFFF, case.level,
                          ecx=world.context, edx=case.unit_arg,
                          regs={"ebx": E_BX, "esi": E_ESI, "edi": E_EDI},
                          limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_eax:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_eax:#x}")
    for name, register in (("EBX", UC_X86_REG_EBX), ("ECX", UC_X86_REG_ECX),
                           ("EDX", UC_X86_REG_EDX), ("ESI", UC_X86_REG_ESI),
                           ("EDI", UC_X86_REG_EDI), ("EBP", UC_X86_REG_EBP)):
        got = mu.reg_read(register)
        if got != want_regs[name]:
            diffs.append(f"{name} left at {got:#x}, the model wants {want_regs[name]:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(world, rng):
    """The cases that pin each part of the reading."""
    U = world.unit
    return [
        Case(3, 5, 8, 0x40, 0x100, 7, 1, U, world.fakes[0], -1, False),
        Case(-1, 5, 8, 0x40, 0x100, 7, 1, U, world.fakes[0], 0, False),
        Case(8, 5, 8, 0x40, 0x100, 7, 1, U, world.fakes[0], 0, False),
        Case(0, 5, 1, 0x40, 0x100, 7, 1, U, world.fakes[0], 0, True),
        Case(0, 5, 8, 0x40, 0x100, 5, 1, U, 0, 0, False),
        Case(2, 5, 8, 0x40, 0x100, -3, 2, U, world.fakes[1], 4, False),
        Case(2, 5, 8, 0x40, 0x100, -4, 1, 0, world.fakes[1], 4, False),
        Case(2, 5, 8, 0x40, 0x100, -3, 1, U, world.fakes[1], 2, False),
        Case(2, 5, 8, 0x40, 0x100, -3, 1, U, world.fakes[1], -9, False),
        Case(1, 5, 8, 0x40, 0x80, 0x40, 1, U, world.fakes[2], 0, False),
        Case(1, 5, 8, 0x40, 0x80, 0x3F, 1, U, world.fakes[2], 0, False),
        Case(1, 5, 8, 0x40, 0x80, 6, 1, 0, world.fakes[2], 0, False),
        Case(7, 5, 8, 0x40, 0x80, 9, 1, U, world.fakes[3], 0, False),
        Case(0, 5, 8, 0x40, 0x80, 0, 1, U, world.fakes[3], 0, False),
    ]


def random_cases(rng, world, count):
    """Other ids, other table fields, other row shorts and fallback answers."""
    choices_unit = (0, world.unit) + tuple(world.fakes)
    cases = []
    for _ in range(count):
        cnt = rng.randrange(1, ROWS)
        skill = rng.randrange(-2, cnt + 2)
        base_zero = skill == 0 and rng.random() < 0.25
        cases.append(Case(skill, rng.randrange(0, 20), cnt,
                          rng.choice((1, 2, 0x40, rng.randrange(0x80, 0x1000))),
                          rng.randrange(0x40, 0x2000),
                          rng.randrange(-0x8000, 0x8000),
                          rng.choice((0, 1, 2, 1)),
                          rng.choice(choices_unit),
                          rng.choice(choices_unit),
                          rng.randrange(-0x8000, 0x8000),
                          base_zero))
    return cases[:count]


def describe(case):
    return (f"id {case.skill_id}, count {case.count}, short {case.row_short:#x}, "
            f"limit {case.limit:#x}, unit {case.unit_arg:#x}, fallback {case.fallback:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases(world, rng)
    cases += random_cases(rng, world, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} branch FUN_{BRANCH:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
