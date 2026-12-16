# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's charge missile pick, FUN_004f21b0.

Run: cd tools/emu; .venv/bin/python -u skill_charge_missile_pick.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004f21b0

skill-functions.md:50 names this function as the client missile pick and lists
the Skills.txt fields it reads; item-stat-state.md:47 names `FUN_006256b0` as
the state lookup on a unit. The mask byte at 0x6ce270 reads as 4 (bit 2, the
charge-up flag) from the image. Read from the disassembly
(0x4f21b0..0x4f225a) and from the two callees, `FUN_006256b0` (`RET 8`) and
`FUN_00625d00` (a thunk to `FUN_00625350`, `RET 0xc`). Run by
`tools/emu/skill_charge_missile_pick.py` (`--mutation-check`), which hooks both
callees, seeds the data table at 0x744304 and the Skills rows, then compares
the call log, the answer, ESP and EIP with a model. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4f21b0 0x4f2260 /tmp/d.txt`.

ECX the unit and EDX the Skills row index, a plain `RET`. The row is
`[tables+0xb98] + index*0x23c` with the row count at `[tables+0xba0]`; a
negative index, an index at or past that count and a null row base answer -1.
The row byte `+4` has to carry the mask at 0x6ce270, the aurastate word `+0x80`
has to sit below `[tables+0xc4]` (the state count) and the aurastat1 word
`+0x54` below `[tables+0xbd4]` (the stat count). The unit's state lookup runs
next, its answer feeds the charge count, held to 1..3, and that count picks
cltmissilea, b or c at row `+0xea`, `+0xec` or `+0xee`. A row that misses a
gate answers cltmissilea at `+0xea`, sign extended.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "index_negative_ignored",
    "index_bound_off_by_one",
    "row_base_null_ignored",
    "stride_wrong",
    "flag_gate_dropped",
    "flag_mask_wrong",
    "flag_byte_offset_wrong",
    "aurastate_negative_ok",
    "aurastate_count_dropped",
    "aurastate_word_offset_wrong",
    "aurastat_negative_ok",
    "aurastat_count_dropped",
    "aurastat_word_offset_wrong",
    "state_lookup_dropped",
    "state_argument_wrong",
    "state_unit_wrong",
    "state_answer_zero_ignored",
    "charge_lookup_dropped",
    "charge_argument_wrong",
    "charge_list_wrong",
    "charge_third_argument_wrong",
    "clamp_low_wrong",
    "clamp_high_wrong",
    "pick_base_wrong",
    "fallback_word_wrong",
    "fallback_unsigned",
    "ret_word_wrong",
)

FUNC = 0x4F21B0
NAME = "skill_charge_missile_pick"
TABLES_POINTER = 0x744304                         # the data table pointer
TABLES_SIZE = 0xC00
STATE_COUNT = 0xC4                                # the state count word
ROW_BASE = 0xB98                                  # the Skills row array
ROW_COUNT = 0xBA0                                 # the Skills row count
STAT_COUNT = 0xBD4                                # the ItemStatCost row count
MASK_BYTE = 0x6CE270                              # the charge-up mask, 4
CHARGE_FLAG = 4                                   # the mask value the row byte carries
ROW_STRIDE = 0x23C
FLAGS_BYTE = 4                                    # the row's flag byte
EXTRA_BYTE = 5                                    # the next byte, for an offset claim
AURASTAT1 = 0x54
AURASTATE = 0x80
AURASTAT_ALT = 0x58
AURASTATE_ALT = 0x82
CLTMISSILE = 0xE8                                 # unused by this function
CLTMISSILE_A = 0xEA
STATE_LOOKUP = 0x6256B0                           # FUN_006256b0, RET 8
CHARGE_COUNT = 0x625D00                           # FUN_00625d00, RET 0xc
STATE_LIST = 0x5A5A5A5A                           # what the state lookup answers
ALT_STATE = 7
ALT_STAT = 9
SIGN_MASK = 0xFFFFFFFF
WORD_MASK = 0xFFFF
ENTRY_BYTES = 4
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


def short(value):
    """A row word read as a signed short, the way MOVSX reads it."""
    return value - 0x10000 if value >= 0x8000 else value


def word(machine, address, value):
    machine.mu.mem_write(address, struct.pack("<H", value & WORD_MASK))


class Row:
    """One Skills.txt row: the fields this function reads and the three missiles."""

    def __init__(self, index, flags=CHARGE_FLAG, aurastat=3, aurastate=2, missiles=None,
                 extra=0, alt_stat=ALT_STAT, alt_state=ALT_STATE):
        self.flags = flags
        self.aurastat = aurastat
        self.aurastate = aurastate
        self.extra = extra
        self.alt_stat = alt_stat
        self.alt_state = alt_state
        self.missiles = ((0x100 + index, 0xFFFD - index, 0x0102 + index, 0x0103 + index)
                         if missiles is None else tuple(missiles))

    def fallback(self, claim):
        """What the row answers when a gate rejects it."""
        if claim == "fallback_word_wrong":
            return short(self.missiles[0])
        if claim == "fallback_unsigned":
            return self.missiles[1] & WORD_MASK
        return short(self.missiles[1])

    def write(self, machine, address):
        machine.mu.mem_write(address, pattern(ROW_STRIDE))
        machine.mu.mem_write(address + FLAGS_BYTE, bytes([self.flags & 0xFF]))
        machine.mu.mem_write(address + EXTRA_BYTE, bytes([self.extra & 0xFF]))
        word(machine, address + AURASTAT1, self.aurastat)
        word(machine, address + AURASTATE, self.aurastate)
        word(machine, address + AURASTAT_ALT, self.alt_stat)
        word(machine, address + AURASTATE_ALT, self.alt_state)
        for offset, value in zip((CLTMISSILE, CLTMISSILE_A, CLTMISSILE_A + 2, CLTMISSILE_A + 4),
                                 self.missiles, strict=True):
            word(machine, address + offset, value)


class Case:
    """One pick: the table it reads, the rows and the two callee answers."""

    def __init__(self, machine, index=1, unit=None, row_count=4, rows=None, state_count=16,
                 stat_count=32, base=None, state_answer=STATE_LIST, charge_answer=2):
        self.index = index
        self.unit = machine.alloc(16) if unit is None else unit
        self.row_count = row_count
        self.state_count = state_count
        self.stat_count = stat_count
        self.rows = list(rows) if rows is not None else [Row(i) for i in range(5)]
        self.base = machine.alloc(ROW_STRIDE * len(self.rows)) if base is None else base
        self.state_answer = state_answer
        self.charge_answer = charge_answer
        self.mask = CHARGE_FLAG

    def arm(self, machine):
        """Seed the data table, the rows and the mask byte the pick reads."""
        tables = machine.alloc(TABLES_SIZE)
        machine.w32(tables + STATE_COUNT, self.state_count)
        machine.w32(tables + ROW_BASE, self.base)
        machine.w32(tables + ROW_COUNT, self.row_count)
        machine.w32(tables + STAT_COUNT, self.stat_count)
        machine.w32(TABLES_POINTER, tables)
        if self.base:
            for index, row in enumerate(self.rows):
                row.write(machine, self.base + index * ROW_STRIDE)
        self.mask = machine.read(MASK_BYTE, 1)[0]

    def row_for(self, index):
        """The row the bounds gate admits, or None."""
        return self.rows[index] if 0 <= index < self.row_count else None


def simulate(case, claim=None):
    """The calls a pick makes and the answer it returns."""
    events = []
    row = case.row_for(case.index)
    if row is None:
        if case.index < 0 and claim == "index_negative_ignored":
            row = case.rows[0]
        elif 0 <= case.index == case.row_count and claim == "index_bound_off_by_one" \
                and case.index < len(case.rows):
            row = case.rows[case.index]
        else:
            return events, -1
    if case.base == 0 and claim != "row_base_null_ignored":
        return events, -1
    if claim == "stride_wrong":
        row = case.rows[(case.index * 2) % len(case.rows)]
    mask = case.mask ^ CHARGE_FLAG if claim == "flag_mask_wrong" else case.mask
    flags = row.extra if claim == "flag_byte_offset_wrong" else row.flags
    if claim != "flag_gate_dropped" and (flags & mask) == 0:
        return events, row.fallback(claim)
    state = row.alt_state if claim == "aurastate_word_offset_wrong" else row.aurastate
    if claim != "aurastate_negative_ok" and state < 0:
        return events, row.fallback(claim)
    if claim != "aurastate_count_dropped" and state >= case.state_count:
        return events, row.fallback(claim)
    stat = row.alt_stat if claim == "aurastat_word_offset_wrong" else row.aurastat
    if claim != "aurastat_negative_ok" and stat < 0:
        return events, row.fallback(claim)
    if claim != "aurastat_count_dropped" and stat >= case.stat_count:
        return events, row.fallback(claim)
    if claim != "state_lookup_dropped":
        owner = 0 if claim == "state_unit_wrong" else case.unit
        key = stat if claim == "state_argument_wrong" else state
        events.append(("state", owner, key))
    if claim != "state_answer_zero_ignored" and case.state_answer == 0:
        return events, row.fallback(claim)
    if claim != "charge_lookup_dropped":
        listing = 0 if claim == "charge_list_wrong" else case.state_answer
        key = state if claim == "charge_argument_wrong" else stat
        third = 1 if claim == "charge_third_argument_wrong" else 0
        events.append(("charge", listing, key, third))
    count = case.charge_answer
    if count <= 1:
        pick = 0 if claim == "clamp_low_wrong" else 1
    elif count >= 3:
        pick = 2 if claim == "clamp_high_wrong" else 3
    else:
        pick = count
    if pick == 1 and claim == "pick_base_wrong":
        pick = 0
    return events, short(row.missiles[pick])


def entry_stack():
    """The ESP machine.call starts FUN_004f21b0 at: a return word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


class World:
    """The rig: the two callees hooked, each call logged."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(STATE_LOOKUP, self.on_state, 2)
        machine.hook(CHARGE_COUNT, self.on_charge, 3)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_state(self, machine):
        self.events.append(("state", machine.arg(0), machine.arg(1)))
        return self.case.state_answer

    def on_charge(self, machine):
        self.events.append(("charge", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.charge_answer


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & SIGN_MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real pick against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer = simulate(case, claim)
    diffs = []
    machine.call(FUNC, ecx=case.unit, edx=case.index & SIGN_MASK, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_answer & SIGN_MASK:
        diffs.append(f"EAX left at {got:#x}, the model wants {want_answer & SIGN_MASK:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (0 if claim == "ret_word_wrong" else ENTRY_BYTES)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    for name, register in (("ESI", UC_X86_REG_ESI), ("EDI", UC_X86_REG_EDI)):
        value = mu.reg_read(register)
        if value != 0:
            diffs.append(f"{name} left at {value:#x}, the model wants 0")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                    # a charged row, two charges
        Case(machine, charge_answer=1),                                   # one charge
        Case(machine, charge_answer=0),                                   # no charge
        Case(machine, charge_answer=-1),                                  # a negative charge count
        Case(machine, charge_answer=5),                                   # a count past the clamp
        Case(machine, state_answer=0),                                    # the state is not on the unit
        Case(machine, index=-1),                                          # a negative index
        Case(machine, index=4),                                           # an index at the count
        Case(machine, base=0, index=0),                                    # no row array
        Case(machine, index=0, rows=[Row(0, flags=0)] + [Row(i) for i in range(1, 5)]),  # a plain row
        Case(machine, index=0, rows=[Row(0, flags=0, extra=CHARGE_FLAG)] + [Row(i) for i in range(1, 5)]),
        Case(machine, index=0, rows=[Row(0, aurastate=-1)] + [Row(i) for i in range(1, 5)]),
        Case(machine, index=0, rows=[Row(0, aurastate=16)] + [Row(i) for i in range(1, 5)]),
        Case(machine, index=0, rows=[Row(0, aurastat=-1)] + [Row(i) for i in range(1, 5)]),
        Case(machine, index=0, rows=[Row(0, aurastat=32)] + [Row(i) for i in range(1, 5)]),
        Case(machine, unit=0),                                             # a null unit
        Case(machine, row_count=1, rows=[Row(0)], index=0),                # a single row table
        Case(machine, index=3, state_count=8, stat_count=8, charge_answer=4),
    ]


def random_cases(rng, machine, count):
    """Picks of other indexes, rows and callee answers."""
    cases = []
    for _ in range(count):
        row_count = rng.randrange(1, 6)
        rows = [Row(i,
                    flags=rng.choice((CHARGE_FLAG, 0, 1, 8)),
                    aurastat=rng.choice((0, 3, -1, rng.randrange(0, 40))),
                    aurastate=rng.choice((0, 2, -1, rng.randrange(0, 20))),
                    extra=rng.choice((0, 0, CHARGE_FLAG)))
                for i in range(row_count + 1)]
        cases.append(Case(machine,
                          index=rng.choice((-1, 0, 1, row_count - 1, row_count, row_count + 2)),
                          unit=rng.choice((0, machine.alloc(16))),
                          row_count=row_count,
                          rows=rows,
                          state_count=rng.randrange(1, 24),
                          stat_count=rng.randrange(1, 40),
                          state_answer=rng.choice((STATE_LIST, 0, rng.getrandbits(32))),
                          charge_answer=rng.choice((0, 1, 2, 3, 4, -3, rng.getrandbits(8)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"index {case.index}, unit {case.unit:#x}, rows {case.row_count}, "
            f"state {case.state_count}, stat {case.stat_count}, "
            f"state answer {case.state_answer:#x}, charge {case.charge_answer}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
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
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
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