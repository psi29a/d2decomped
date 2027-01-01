# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004d9f40 (state_end) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_end.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d9f40

FUN_004d9f40(unit, state) - fastcall, plain RET - runs what a state's end
does (states.md "Plumbing d2d does its own way": "a state's end: its remfunc
and Chilling Armor's event taken off"; net-packets.md:486 lists it beside
FUN_004d9c30 in the C->S 0xa9 handler; function-ids.md:53 pins the remfunc
table and its gate to this function). Its body:

- a null unit, a state below 0 or one at or above the States.txt count
  (the unsigned compare against [0x744304] + 0xc4) returns without anything;
- the state's row is [[0x744304] + 0xbc] + state * 0x3c (states_row's layout),
  and its remfunc id - the signed word at +0x1c, function-ids.md's States.txt
  `remfunc` - picks a table entry at DAT_0072a710: within 0..0x1d and a
  non-zero entry calls it as fastcall (ECX the unit, EDX the state);
- when the word at +0x30 reads as a signed value of 0 or more, the unit's stat
  list for the state (FUN_006256b0, stdcall) is looked up and, when it exists,
  `unit_event_remove(unit, 1, state)` (FUN_004dc190, names.tsv: ECX the unit,
  EDX the type, stack the state) takes Chilling Armor's event off.

One caller, FUN_0045ef60 at `0x45ef7e` (XrefsTo measured 2026-12-27). The
oracle plants the data block pointer, count and rows around a sentinel-filled
row, replaces the 30 remfunc table entries with three logged stub-region slots
and hooks the two callees; every case compares the ordered call log - which
callback fired, the stat-list lookup's arguments and the event removal's - and
the EBX / ESI / EDI and stack invariants. Fixed cases cover a full end, a
state at the count, a negative state, an out-of-range remfunc, an empty table
entry, a negative +0x30 gate, a null unit and a stat list that does not exist;
random cases re-roll them. Every mutation must be caught by a fixed case, so
`--count 1` proves the same thing as the default run.

No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_ECX,
                               UC_X86_REG_EIP, UC_X86_REG_EDI, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4D9F40                # the state's end itself
TXT_POINTER = 0x744304         # the merged data block's pointer (states_row.py)
ROWS_BASE = 0xBC               # [block + 0xbc]: the States.txt rows
COUNT_WORD = 0xC4              # [block + 0xc4]: the States.txt count
ROW_STRIDE = 0x3C              # a row's bytes
SET_FIELD = 0x1A               # States.txt setfunc, just below remfunc (function-ids.md:52)
REM_FIELD = 0x1C               # States.txt remfunc (function-ids.md:53)
GATE_FIELD = 0x30              # the word gating the stat-list lookup
REM_TABLE = 0x72A710           # DAT_0072a710: 30 function pointers
REM_LIMIT = 0x1E               # the table's length
STATLIST = 0x6256B0            # FUN_006256b0, the unit's stat list for a state
EVENT_REMOVE = 0x4DC190        # FUN_004dc190, unit_event_remove (names.tsv)
EVENT_TYPE = 1                 # the type this path passes
SLOTS = 3                      # remfunc table entries point at three stub slots
CALLBACK_BASE = emu.STUB + 0xE000
BLOCK = 0x400                  # sentinel-filled room for the data and row blocks (every random state fits a row)
FILL = 0xA7                    # the filler byte
KEEP_EBX = 0x40000011          # register sentinels the run must restore
KEEP_ESI = 0x60000033
KEEP_EDI = 0x20000055
MASK = 0xFFFFFFFF
LIMIT = 100_000

MUTATIONS = (
    "the_remfunc_field_moves",         # the setfunc word at +0x1a picks the callback
    "the_null_unit_is_not_rejected",   # a null unit still runs the row's steps
    "the_remove_flag_moves",           # unit_event_remove is passed type 2
    "the_statlist_argument_order",     # the stat-list lookup gets (state, unit)
    "the_cb_loses_the_state",          # the callback is called with EDX 0
    "the_stat_gate_field_moves",       # the gate reads +0x2e instead of +0x30
)

Case = namedtuple("Case", "unit state count set_word rem_word gate_word statlist_answer table_zero")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def s16(value):
    """A word read as the signed short the comparisons see."""
    return ((value + 0x8000) & 0xFFFF) - 0x8000


def model(case, mutation):
    """The ordered call log under a mutation; the real flow is no-mutation."""
    calls = []
    if not case.unit:
        if mutation != "the_null_unit_is_not_rejected":
            return calls
    elif case.state < 0 or case.state >= case.count:
        return calls
    rem = s16(case.rem_word)
    if mutation == "the_remfunc_field_moves":
        rem = s16(case.set_word)
    # the entry at s16(rem_word) is the one run() zeros; a callback only fires on a full one
    if 0 <= rem < REM_LIMIT and not (case.table_zero and rem == s16(case.rem_word)):
        calls.append(("cb", rem % SLOTS,
                      0 if mutation == "the_cb_loses_the_state" else case.unit, case.state))
    gate = s16(case.gate_word)
    if mutation == "the_stat_gate_field_moves":
        gate = max(gate, 0)           # the filler words read as 0, a positive gate
    if gate >= 0:                      # the lookup itself always runs; its answer gates the removal
        pair = (case.state, case.unit) if mutation == "the_statlist_argument_order" \
            else (case.unit, case.state)
        calls.append(("statlist",) + pair)
        if case.statlist_answer:
            flag = 2 if mutation == "the_remove_flag_moves" else EVENT_TYPE
            calls.append(("remove", case.unit, flag, case.state))
    return calls


class Rig:
    """One emulated game.exe: the function runs for real over planted blocks;
    the callbacks are stub slots and the two callees are hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        self.block_addr = machine.alloc(BLOCK)
        self.rows_addr = machine.alloc(BLOCK)
        for index in range(SLOTS):
            machine.slots[CALLBACK_BASE + 16 * index] = (f"remfunc-{index}",
                                                         lambda e, i=index: self.on_cb(i, e))
        machine.hook(STATLIST, self.on_statlist, 2)
        machine.hook(EVENT_REMOVE, self.on_remove, 1)

    def on_cb(self, index, current):
        """A remfunc callback (ECX the unit, EDX the state): logged."""
        self.calls.append(("cb", index, current.mu.reg_read(UC_X86_REG_ECX),
                           current.mu.reg_read(UC_X86_REG_EDX)))
        return (0, 0)                    # a fastcall callback takes no stack args

    def on_statlist(self, current):
        """FUN_006256b0(unit, state), stdcall: logged, then the case's answer."""
        self.calls.append(("statlist", current.arg(0), current.arg(1)))
        return self.case.statlist_answer

    def on_remove(self, current):
        """FUN_004dc190(unit in ECX, type in EDX, stack state): logged."""
        self.calls.append(("remove", current.mu.reg_read(UC_X86_REG_ECX),
                           current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
        return 0

    def run(self, case):
        """One call against the real code. Returns every observation."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        # every row is filler; only the case's own state's row carries its words
        row = bytearray(bytes([FILL]) * BLOCK)
        offset = case.state * ROW_STRIDE
        if 0 <= offset <= BLOCK - GATE_FIELD - 2:
            row[offset + SET_FIELD:offset + SET_FIELD + 2] = struct.pack("<h", s16(case.set_word))
            row[offset + REM_FIELD:offset + REM_FIELD + 2] = struct.pack("<h", s16(case.rem_word))
            row[offset + GATE_FIELD:offset + GATE_FIELD + 2] = struct.pack("<h", s16(case.gate_word))
        machine.w32(self.block_addr + ROWS_BASE, self.rows_addr)
        machine.w32(self.block_addr + COUNT_WORD, case.count & MASK)
        mu.mem_write(self.rows_addr, bytes(row))
        for index in range(REM_LIMIT):
            zero = case.table_zero and index == s16(case.rem_word)
            machine.w32(REM_TABLE + 4 * index, 0 if zero else CALLBACK_BASE + 16 * (index % SLOTS))
        self.calls.clear()
        try:
            machine.call(ADDR, ecx=case.unit & MASK, edx=case.state & MASK,
                         regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI},
                         limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        return {
            "calls": list(self.calls),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "esp_ok": mu.reg_read(UC_X86_REG_ESP) == emu.STACK + emu.STACK_SIZE - 0x1000,
        }


def compare(number, case, got, mutation):
    """The call log and the invariants against the model's. Raises on the first
    difference."""
    want = model(case, mutation)
    if [tuple(e) for e in got["calls"]] != [tuple(e) for e in want]:
        raise SystemExit(f"case {number}: call log differs:\n  got  {got['calls']}\n  want {list(want)}")
    for name, keep in (("ebx", KEEP_EBX), ("esi", KEEP_ESI), ("edi", KEEP_EDI)):
        if got[name] != keep:
            raise SystemExit(f"case {number}: {name} is {got[name]:#x}, expected {keep:#x}")
    if not got["esp_ok"]:
        raise SystemExit(f"case {number}: the stack pointer did not come back")


def fixed_cases(rig):
    unit, alive = 0x12345678, 0xBEEF0001
    return [
        # a full end: the callback fires, the stat list exists, the event comes off
        Case(unit, 3, 8, 5, 7, 1, alive, False),
        # the state at the count: nothing runs
        Case(unit, 8, 8, 5, 7, 1, alive, False),
        # a negative state: nothing runs
        Case(unit, -1, 8, 5, 7, 1, alive, False),
        # an out-of-range remfunc: only the stat-list path stays
        Case(unit, 3, 8, 5, -1, 1, alive, False),
        # a valid remfunc whose table entry is empty: no callback, the rest runs
        Case(unit, 3, 8, 5, 7, 1, alive, True),
        # the +0x30 gate below zero: the callback fires, no stat list, no removal
        Case(unit, 3, 8, 5, 7, -2, alive, False),
        # a null unit: nothing runs whatever the row holds
        Case(0, 3, 8, 5, 7, 1, alive, False),
        # the stat list does not exist: the callback fires and that is all
        Case(unit, 3, 8, 5, 7, 1, 0, False),
    ]


def random_case(rng, rig):
    """Random units, states, counts, row words and answers."""
    return Case(rng.choice([rng.randrange(1, 1 << 20), 0]),
                rng.randrange(-2, 13), rng.randrange(1, 13),
                rng.randrange(-4, 40), rng.choice([rng.randrange(-2, 32), rng.randrange(1 << 16)]),
                rng.choice([-3, -1, 0, 2, 0x7FFF]),
                rng.choice([0xBEEF0001, 0]), rng.random() < 0.2)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    machine.w32(TXT_POINTER, rig.block_addr)
    fixed = fixed_cases(rig)
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng, rig) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        compare(number, case, rig.run(case), mutation)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (state_end)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()