#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's three-stat pass, FUN_006275b0.

    cd tools/emu
    .venv/bin/python stat_cap_pass.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006275b0

collision.md:4240 names `FUN_006275b0(owner)` without its body. What follows is the
disassembly at 0x6275b0..0x6276b5, and each block's behaviour is measured by this script.

```asm
006275b0  push ebp / mov ebp, esp / push esi / mov esi, [ebp + 8]   ; one stack word: a unit
006275b7  test esi, esi / je end                                    ; no unit, nothing
006275bf  push ebx / mov ebx, [esi + 0x5c]                          ; the unit's stat list
006275c3  test ebx, ebx / je end
          three blocks, each for one pair of stats (id 10 from id 11, 8 from maxmana 9,
          6 from maxlife 7):
006275cb  mov eax, [0x744304] / cmp dword ptr [eax + 0xbd4], 0xa    ; the row count ...
006275d7  push edi                                                 ; ... against this block's id
006275d8  jle no_row                                               ; a table short of it: value 0
006275da  mov eax, [eax + 0xbcc] / add eax, 0xca8                  ; its row is that far on
006275eb  push eax / mov edi, 0xa0000 / call 0x624f60              ; the unit's value of stat 10
006275f6  mov edi, eax                                             ; (the constant is dead)
006275f8  push esi / call 0x625db0                                 ; the value of stat 11
006275fe  cmp edi, eax / jle next                                  ; only when it is the higher one
00627602  sub eax, edi                                             ; the difference between them ...
00627606  push 0 / push eax / push 0xa / push ebx                  ; ... added to stat 10
0062760c  call 0x627030                                            ; (list, id, delta, flag) RET 0x10
          next: [esi + 0x5c] is re-read at 0x627611 and the same block runs for
          id 8 against maxmana (0x625d60) with 0x80000, then at 0x627661 for
          id 6 against maxlife (0x625d10) with 0x60000.
end:      pop edi / pop ebx / pop esi / pop ebp / ret 4
```

Measured here: the three constants (0xa0000, 0x80000, 0x60000) are set into EDI and
overwritten by `mov edi, eax` before anything reads them, so no case can see them. The row
count at `[0x744304]+0xbd4` is compared with each block's own id, and a table short of that
row leaves the block's value at zero rather than dropping the block — the source stat is
still read and the difference is still added. Each block re-reads the unit's stat list, so
a list replaced between blocks reaches the next one.

XrefsTo (measured 2026-12-23) finds two callers: `FUN_0055c730` at 0x55c83b and
`FUN_004c0ec0` at 0x4c0f08, the item detach's `update` argument.

Not traced: what stats 6, 8, 10 and 11 are named in ItemStatCost.txt, and whether the dead
constants were meant to be a floor.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6275B0

TABLES = 0x744304                           # the data tables, rows of ItemStatCost at +0xbcc
ROW_COUNT = 0xBD4                           # how many there are
ROW_BASE = 0xBCC
ROW_SIZE = 0x144                            # stats.md:100
UNIT_LIST = 0x5C                            # a unit's stat list
BLOCKS = ((10, 0x625DB0), (8, 0x625D60), (6, 0x625D10))     # each block's id and source getter
ROW_VALUE = 0x624F60                        # the unit's value of a row's stat, RET 4
ADD_STAT = 0x627030                         # (list, id, delta, flag), RET 0x10

PATTERN = 0xCDCDCDCD
CALL_LIMIT = 900
HARD_CAPS = (0xA_0000, 0x8_0000, 0x6_0000)  # the three constants EDI takes and loses
NO_UNIT = 0

CLAIMS = (
    "row_bound_one_off",                     # a table with exactly that many rows still used
    "row_offset_unscaled",                   # tables + 0xbcc + id instead of id * 0x144
    "hard_cap_used_as_the_value",            # the dead constant read where the row's value is
    "missing_row_skips_block",               # a table short of the row dropping the whole block
    "delta_sign_flipped",                    # the difference added the other way round
    "comparison_unsigned",                   # the two values compared without their sign
    "stat_id_stepped",                       # each block's id passed one higher
    "flag_word_not_zero",                    # a word other than zero for the add's last argument
    "list_read_once",                        # the list cached instead of re-read per block
    "blocks_reordered",                      # the blocks run in the other order
    "null_unit_still_calls",                 # the guards dropped and the getters still asked
    "add_never_made",                        # the difference computed and not added
)


class CaseFailure(Exception):
    pass


def describe(case):
    """A line saying which case failed."""
    return (f"row count {case['row_count']}, values {tuple(case['values'])}, "
            f"sources {tuple(case['sources'])}")


class World:
    """Hooks each callee as a recorder and stages the tables global and the unit."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.answers = {}
        self.case = None
        for index, (_identifier, getter) in enumerate(BLOCKS):
            machine.hook(getter, lambda callee, index=index: self.on_getter(callee, index), 1)
        machine.hook(ROW_VALUE, self.on_row_value, 1)
        machine.hook(ADD_STAT, self.on_add_stat, 4)

    def build(self, case):
        """Stage the tables global, a unit with a stat list and the frame's pattern."""
        self.case = case
        machine = self.machine
        self.tables = machine.alloc(0xE00)
        self.units = [machine.alloc(0x200) for _ in range(2)]
        self.lists = [machine.alloc(0x100, zero=False) for _ in range(3)]
        machine.w32(TABLES, self.tables)
        machine.w32(self.tables + ROW_COUNT, case["row_count"])
        machine.w32(self.tables + ROW_BASE, case["rows_base"])
        for list_address in self.lists:
            for slot in range(0x40):
                machine.w32(list_address + slot * 4, PATTERN)
        unit = self.units[case["unit_index"]]
        for slot in range(0x80):
            machine.w32(unit + slot * 4, PATTERN)
        machine.w32(unit + UNIT_LIST, self.lists[0])
        case["unit"] = NO_UNIT if case["no_unit"] else unit
        # Each block's answer is keyed by the row address it asks about, so a block whose row is
        # missing cannot take the next block's value.
        self.answers = {rows_for(case, index): case["values"][index] for index in range(3)}

    def note(self, name, args):
        """Record one call with its words."""
        self.calls.append((name,) + tuple(word & 0xFFFFFFFF for word in args))

    def on_getter(self, callee, index):
        """A block's source stat: the unit in its stack word, and the answer it gets."""
        unit = callee.arg(0)
        self.note("getter", (index, unit))
        if self.case["swap_list"] and index == 0:
            self.machine.w32(unit + UNIT_LIST, self.lists[1])     # a list replaced between blocks
        return self.case["sources"][index]

    def on_row_value(self, callee):
        """The unit's value of the row this block asks about."""
        listed = callee.mu.reg_read(UC_X86_REG_EBX)
        row = callee.arg(0)
        self.note("row", (listed, row))
        return self.answers.get(row, 0)

    def on_add_stat(self, callee):
        """The stat-list add: the list, the id, the difference and its last word."""
        self.note("add", (callee.arg(0), callee.arg(1), callee.arg(2), callee.arg(3)))
        return 0


def rows_for(case, index, claim=None):
    """The row address a block passes: `id * 0x144` on from the table's rows."""
    identifier = BLOCKS[index][0]
    base = case["rows_base"] + (identifier if claim == "row_offset_unscaled" else 0)
    return base + (identifier if claim == "row_offset_unscaled" else identifier * ROW_SIZE)


def listed_for(case, index, claim=None):
    """The stat list a block works on: re-read each time, so a swap reaches the next block."""
    if case["no_unit"]:
        return 0
    first = case["lists"][0]
    if not case["swap_list"] or index == 0 or claim == "list_read_once":
        return first
    return case["lists"][1]


def model(case, claim=None):
    """The calls a run records, as a list."""
    log = []
    order = (0, 1, 2) if claim != "blocks_reordered" else (2, 1, 0)
    for index in order:
        identifier = BLOCKS[index][0]
        has_row = case["row_count"] > identifier
        if claim == "row_bound_one_off":
            has_row = case["row_count"] >= identifier
        listed = listed_for(case, index, claim)
        value = HARD_CAPS[index] if claim == "hard_cap_used_as_the_value" else case["values"][index]
        current = value if has_row else 0                       # a table short of the row: zero
        source = case["sources"][index]
        above = (current > source) if claim != "comparison_unsigned" \
            else ((current & 0xFFFFFFFF) > (source & 0xFFFFFFFF))
        skipped = case["no_unit"] and claim != "null_unit_still_calls"
        dropped = not has_row and claim == "missing_row_skips_block"
        if skipped or dropped:
            continue
        if has_row:
            log.append(("row", listed & 0xFFFFFFFF, rows_for(case, index, claim)))
        log.append(("getter", index, case["unit"] & 0xFFFFFFFF))
        if above and claim != "add_never_made":
            delta = current - source if claim == "delta_sign_flipped" else source - current
            passed = identifier + 1 if claim == "stat_id_stepped" else identifier
            last = case["flag"] if claim == "flag_word_not_zero" else 0   # game.exe pushes zero
            log.append(("add", listed & 0xFFFFFFFF, passed, delta & 0xFFFFFFFF, last))
    return log


def make(**overrides):
    """One case over the shared shape."""
    case = {"row_count": 12, "rows_base": 0x30_0000, "values": (5, 6, 7), "sources": (1, -2, 3),
            "unit_index": 0, "no_unit": False, "lists": None, "swap_list": False, "flag": 3}
    case.update(overrides)
    return case


def fixed_cases():
    """Each block taking its difference, each guard and a table short of each id."""
    return [
        ("all three differences", make(values=(5, 6, 7), sources=(1, -2, 3))),
        ("no difference anywhere", make(values=(-9, -8, -7), sources=(-4, -3, -2))),
        ("a table one row short of the first id", make(row_count=10)),
        ("a table one row short of the second", make(row_count=8)),
        ("a table one row short of the third", make(row_count=6)),
        ("an empty table", make(row_count=0)),
        ("a list replaced between blocks",
         make(swap_list=True, values=(5, 6, 7), sources=(1, -9, 3))),
        ("equal values everywhere", make(values=(4, 4, 4), sources=(4, 4, 4))),
        ("a negative source stat", make(values=(2, 3, 4), sources=(-6, 7, -8))),
        ("no unit at all", make(no_unit=True)),
        ("a unit in the second slot", make(unit_index=1, values=(5, 6, 7), sources=(1, -2, 3))),
    ]


def random_cases(rng, count):
    """Random row counts, values and sources."""
    cases = []
    for number in range(count):
        cases.append((f"random {number}", make(
            row_count=rng.choice([rng.randrange(0, 16), rng.randrange(4, 13)]),
            rows_base=rng.choice([0x30_0000, rng.randrange(0x20_0000, 0x60_0000)]),
            values=tuple(rng.choice([rng.randrange(-8, 12), rng.randrange(-4, 8)])
                         for _ in range(3)),
            sources=tuple(rng.choice([rng.randrange(-8, 12), rng.randrange(0, 6)])
                          for _ in range(3)),
            unit_index=rng.choice([0, 0, 1]), no_unit=rng.choice([False, False, True]),
            swap_list=rng.choice([False, False, True]),
            flag=rng.choice([3, 3, rng.randrange(4)]))))
    return cases


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent one when a claim is given."""
    world.calls.clear()
    world.build(case)
    lists = [address for address in (world.lists[0], world.lists[1])]
    case["lists"] = lists
    want = model(dict(case), claim)
    machine.call(ADDR, case["unit"], limit=CALL_LIMIT, edx=0)
    if world.calls != want:
        diffs = []
        for index, (got, expected_call) in enumerate(zip(world.calls, want)):
            if got != expected_call:
                diffs.append(f"call {index} {got} wants {expected_call}")
                break
        else:
            diffs.append(f"{len(world.calls)} calls recorded, the model wants {len(want)}")
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description="the three-stat pass of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    fixed = fixed_cases()
    cases = fixed + random_cases(random.Random(args.seed), max(0, args.count - len(fixed)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_006275b0 stat_cap_pass")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = f"case {number} {name}: {err}"
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_006275b0.{claim} — {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()