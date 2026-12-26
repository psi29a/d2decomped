# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004C71F0 (skill_pattern_missiles), the pattern burst emitter.

    cd tools/emu && .venv/bin/python skill_pattern_missiles.py --exe <game.exe> --mutation-check

# gaps-runs: 004c71f0

Fastcall: ECX a count, EDX a zeroed creation record (missiles.md
"Shared creation and data helpers"; the callers FUN_004ccd20 and FUN_004cce40
pass max(computed, 1) that way). (count - 1) / 5 above 7 -- C truncating
division -- fails an assert triad: FUN_00408090 hands back its own return
address, FUN_00408a60 reports it against the Skills.cpp string at 0x6cc837 and
ExitProcess(-1) ends the run. Otherwise the record's +0x1c/+0x20 take 14 and
-14 and go out through FUN_004cd540, then while a remaining count (count - 1)
is nonzero: up to four inner steps of two products each -- cross-products of
the small tables at 0x6dae00/0x6dae1c/0x6dae2c/0x6dae48 -- and after them one
tail pair from 0x6dade0/0x6dadc0, every pair emitted through FUN_004cd540.
Seven outer rounds at most (the offset below 0x1c). Checked against game.exe
only; d2d's client bursts are ported separately.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "gate_threshold_wrong",
    "initial_pair_wrong",
    "inner_first_product_swapped",
    "second_emit_missing",
    "remaining_step_wrong",
    "tail_emit_dropped",
    "tail_tables_swapped",
    "outer_bound_wrong",
    "exit_arg_wrong",
    "assert_caller_word_wrong",
    "table_index_base_wrong",
    "remaining_signedness_wrong",
)

FUNC = 0x4C71F0                 # fastcall ECX count, EDX record; plain RET
NAME = "skill_pattern_missiles"
EMIT = 0x4CD540                 # thiscall on the record; plain RET, result unused
ASSERT_REPORT = 0x408A60        # (file string, caller word), caller pops, plain RET
EXIT_PROCESS = 0x681E09         # takes -1 here and never returns
SKILLS_CPP = 0x6CC837           # the assert's source-file string
CALLER_RET = 0x4C721B           # what FUN_00408090 hands back: the call's next byte
GATE_LIMIT = 7                  # (count - 1) / 5 above this fails
INITIAL = (0xE, 0xFFFFFFF2)     # the first pair: 14 and -14
TBL_A = 0x6DAE00                # x-ish coefficients, indexed 0..0x18
TBL_B = 0x6DAE1C
TBL_C = 0x6DAE2C
TBL_D = 0x6DAE48
TAIL_X = 0x6DADE0               # the tail pair's two tables
TAIL_Y = 0x6DADC0
INNER_MAX = 0x10                # the inner offset's bound
OUTER_MAX = 0x1C                # the outer offset's bound
MAX_ITERS = 512                 # a run past this has lost termination


def base():
    """The stack top machine.call starts at; the plain RET restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


def m32(value):
    """A value as the 32-bit unsigned word game.exe would hold."""
    return value & 0xFFFFFFFF


def trunc_div5(count_minus_one):
    """C's (count - 1) / 5: truncated toward zero, as imul + sar + add does."""
    value = count_minus_one
    sign = -1 if value < 0 else 1
    return sign * (abs(value) // 5)


class Case:
    """One run: the count and a zeroed record to fill."""

    def __init__(self, count=1):
        self.count = m32(count)

    def plant(self, machine):
        self.record = machine.alloc(0x60)
        machine.mu.mem_write(self.record, b"\0" * 0x60)


class Rig:
    """Every emit and every assert step recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(EMIT, self.on_emit, 0)
        machine.hook(ASSERT_REPORT, self.on_assert, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def on_emit(self, machine):
        esi = machine.mu.reg_read(UC_X86_REG_ESI)
        self.events.append(("emit", machine.r32(esi + 0x1C), machine.r32(esi + 0x20)))
        return 0

    def on_assert(self, machine):
        self.events.append(("assert_report", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        # the real ExitProcess never returns: send the run to its end here
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        machine.w32(sp, emu.RET_MAGIC)
        self.events.append(("exit_process", m32(machine.arg(0))))
        return 0


def tables(machine):
    """The eight table regions the model reads back from the image."""
    words = {}
    for start, count in ((TBL_A, 24), (TAIL_Y, 16)):
        for index in range(count):
            words[start + 4 * index] = machine.r32(start + 4 * index)
    return words


def plan(machine, case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim."""
    count = case.count if case.count >> 31 == 0 else case.count - 0x100000000
    remaining = count - 1
    words = tables(machine)
    events = []

    def read(base_addr, offset):
        return words[m32(base_addr + offset)]

    def emit(x_word, y_word):
        events.append(("emit", m32(x_word), m32(y_word)))

    gate = GATE_LIMIT - 1 if mutation == "gate_threshold_wrong" else GATE_LIMIT
    if trunc_div5(remaining) > gate:
        caller = 0x4C7211 if mutation == "assert_caller_word_wrong" else CALLER_RET
        events.append(("assert_report", SKILLS_CPP, m32(caller)))
        events.append(("exit_process", 0 if mutation == "exit_arg_wrong" else 0xFFFFFFFF))
        return events

    first_x, first_y = (INITIAL[1], INITIAL[0]) if mutation == "initial_pair_wrong" \
        else INITIAL
    emit(first_x, first_y)

    offset = 0
    guard = 0
    bound = 0x18 if mutation == "outer_bound_wrong" else OUTER_MAX
    while True:
        guard += 1
        if guard > MAX_ITERS:
            raise CaseFailure("the model never finished")
        if remaining == 0:                       # the je at 0x4c7254: only zero stops
            break
        index = 0
        while True:
            stop_at_zero = remaining != 0 if mutation == "remaining_signedness_wrong" \
                else remaining <= 0              # the jle at 0x4c7264
            if stop_at_zero:
                break
            d_word = read(TBL_D, index)
            b_word = read(TBL_B, index)
            c_word = read(TBL_C, m32(offset))
            a_word = read(TBL_A, offset)
            base_index = 4 if mutation == "table_index_base_wrong" else 0
            d_alt = read(TBL_D, m32(index + base_index))
            first = (d_word * c_word, b_word * a_word)
            if mutation == "inner_first_product_swapped":
                first = (b_word * a_word, d_word * c_word)
            emit(*first)
            if mutation != "second_emit_missing":
                emit(d_alt * a_word, b_word * read(TBL_C, offset))
            step = 1 if mutation == "remaining_step_wrong" else 2
            remaining -= step
            index += 4
            if not index < INNER_MAX:
                break
        tail_x, tail_y = read(TAIL_X, offset), read(TAIL_Y, offset)
        if mutation == "tail_tables_swapped":
            tail_x, tail_y = tail_y, tail_x
        if mutation != "tail_emit_dropped":
            emit(tail_x, tail_y)
        remaining -= 1
        offset += 4
        if not offset < bound:
            break
    return events


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    want_events = plan(machine, case, claim)
    machine.call(FUNC, ecx=case.count, edx=case.record, limit=400000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the events were {show(rig.events)}, the model wants {show(want_events)}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    asserted = any(event[0] == "exit_process" for event in want_events)
    if not asserted:                       # the assert path ends wherever ExitProcess did
        esp = mu.reg_read(UC_X86_REG_ESP)
        if esp != base():
            diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(count=1),                                       # the initial pair alone
        Case(count=2),                                       # one inner step then tails
        Case(count=5),                                       # a full inner round
        Case(count=40),                                      # the last count that passes
        Case(count=41),                                      # the assert triad
        Case(count=0),                                       # a negative remaining count
    ]


def random_cases(rng, count):
    """Counts across and past the gate."""
    cases = []
    for _ in range(count):
        cases.append(Case(count=rng.choice([rng.randint(0, 45), rng.randint(-20, 60)])))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"count {case.count:#x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)

    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()