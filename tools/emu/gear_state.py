# SPDX-License-Identifier: GPL-3.0-or-later
"""A state the gear puts on its wearer (stat 98: a full set's), in stock game.exe 1.14d.

Run: cd tools/emu && uv run python gear_state.py --exe /path/to/game.exe [--mutation-check]
     uv run python gear_state.py --exe ... inc --out ../../tests/gear_state_cases.inc

# gaps-runs: 0055b800 0056c740 006336a0

FUN_0055b800 (ItemMode.cpp, a unit's stat callback; ECX game, EDX unit, stack list, key = stat << 16 | layer, old,
new) runs for real on stat 0x62 with FUN_0056c740 (a state's States.txt group taken off; ECX unit, EDX state, stack:
its own too), over runs of up to eight steps on eight made-up States rows: a new sum of the gear's stat, a skill's
state coming on (FUN_0056c740 with 0, then the state set) and a shift back (FUN_0056c740 with 1). The unit's state
bits are a Python set: FUN_00639df0 (has it) and FUN_00639db0 (set or clear) are hooked, FUN_00639e30 (marked for the
clients) is recorded, FUN_006256b0 (the state's stat list) answers none. The claim (Fight::gear_state_changed):
  - a nonzero sum, a negative one too, on a unit without the state takes the rest of its group off and sets it;
  - a 0 on one with it takes its whole group off; both mark the state once;
  - anything else, a row past the table too, does nothing.
FUN_006336a0 (a mod's param; ECX the text, EDX the record, stack the offset and three more) then runs with the name
lookup FUN_006bd3c0 hooked: a digit or '-' first is a number, else a skill's row, a monster type's, a state's, 0.
`inc` writes the runs for tests/game/test_gear_states.cpp. --mutation-check plants defects in the model.
"""
import argparse
import random
import sys
from pathlib import Path

import emu

CALLBACK, GROUP_OFF, PARAM = 0x55B800, 0x56C740, 0x6336A0
TABLES = 0x744304
ROWS, STEPS = 8, 8
GEAR_ROWS = 4                       # rows 0..3 are the gear's, 4..7 a skill's
GEAR, CAST, SHIFT = 0, 1, 2
LINKS = {0x96C7CC: ("Teeth", "might"), 0x96C868: ("demon", "undead", "might"), 0x96BCF0: ("might", "none", "demon", "monsterset")}
MUTATIONS = ("no_group", "keep_group_off", "positive_only", "again", "skill_last", "no_state")


def in_group(groups, row, mask):
    """The states of `row`'s group in `mask` (none for group 0, or a row past the table)."""
    return row < ROWS and sum(1 << other for other in range(ROWS) if groups[row] and groups[other] == groups[row] and mask >> other & 1)


def model(groups, steps, mutation=None, start=0):
    """The unit's states after each step, and the marks."""
    mask, masks, marks = start, [], []
    for step, row, value in steps:
        held = row < ROWS and bool(mask >> row & 1)
        others = 0 if mutation == "no_group" else in_group(groups, row, mask)
        if step == CAST:
            mask = mask & ~others | 1 << row
        elif step == SHIFT:
            mask &= ~others
        elif row < ROWS:
            on = value > 0 if mutation == "positive_only" else value != 0
            if on and (not held or mutation == "again"):
                mask = mask & ~others | 1 << row
                marks.append(row)
            elif not on and held:
                mask &= ~(1 << row) if mutation == "keep_group_off" else ~(others | 1 << row)
                marks.append(row)
        masks.append(mask)
    return masks, marks


class Rig:
    """The two functions over a made-up States table."""

    def __init__(self, exe):
        e = self.e = emu.Emu(exe)
        self.states, self.marks = set(), []
        self.tables, self.rows = e.alloc(0xE00), e.alloc(0x3C * ROWS)
        e.w32(TABLES, self.tables)
        e.w32(self.tables + 0xBC, self.rows)
        e.w32(self.tables + 0xC4, ROWS)
        e.w32(self.tables + 0xBCC, e.alloc(0x144 * 0x63))       # ItemStatCost: row 0x62 has no item event
        e.w32(self.tables + 0xBD4, 0x63)
        self.game, self.unit, self.stat_list = e.alloc(0x200), e.alloc(0x200), e.alloc(0x100)
        e.hook(0x639DF0, lambda m: int(m.arg(1) in self.states), 2)
        e.hook(0x639DB0, self.set_state, 3)
        e.hook(0x639E30, lambda m: self.marks.append(m.arg(1)) or 0, 3)
        e.hook(0x6256B0, lambda m: 0, 2)

    def set_state(self, m):
        (self.states.add if m.arg(2) else self.states.discard)(m.arg(1))
        return 0

    def run(self, groups, steps, start=0):
        """game.exe's states after each step from `start`'s, and its marks."""
        e = self.e
        self.states = {row for row in range(ROWS) if start >> row & 1}
        self.marks = []
        for row, group in enumerate(groups):
            e.mu.mem_write(self.rows + 0x3C * row + 0x1E, group.to_bytes(2, "little"))
        masks = []
        for step, row, value in steps:
            if step == GEAR:
                e.call(CALLBACK, self.stat_list, 0x62 << 16 | row, 0, value & 0xFFFFFFFF, ecx=self.game, edx=self.unit, require_return=True)
            else:
                e.call(GROUP_OFF, int(step == SHIFT), ecx=self.unit, edx=row, require_return=True)
                if step == CAST:
                    self.states.add(row)
            masks.append(sum(1 << row for row in self.states))
        return masks, self.marks


def build(rng, past=False):
    """One run: the rows' groups and its steps (`past`: a layer past the table among them)."""
    groups = [rng.choice((0, 1, 1, 2)) for _ in range(ROWS)]
    steps = []
    for _ in range(STEPS):
        step = rng.choice((GEAR, GEAR, GEAR, CAST, SHIFT))
        row = rng.randrange(GEAR_ROWS) if step == GEAR else rng.randrange(GEAR_ROWS, ROWS)
        if past and step == GEAR and rng.random() < 0.3:
            row = rng.choice((ROWS, ROWS + 1, 0xFFFF))
        steps.append((step, row, rng.choice((0, 0, 1, 1, 2, -1)) if step == GEAR else 0))
    return groups, steps


def param_model(text, mutation=None):
    """FUN_006336a0's answer for a param's text."""
    if not text:
        return 0
    if text[0] == "-" or text[0].isdigit():
        return int(text)
    order = list(LINKS.values())
    if mutation == "skill_last":
        order = order[1:] + order[:1]
    if mutation == "no_state":
        order = order[:2]
    return next((names.index(text) for names in order if text in names), 0)


def params(rig, mutation=None):
    """How many texts FUN_006336a0 reads apart from the model."""
    e = rig.e
    record = e.alloc(0x40)
    links = {}
    for slot, names in LINKS.items():
        links[e.alloc(16)] = names
        e.w32(slot, list(links)[-1])

    def lookup(m):
        names, text = links[m.arg(0)], m.cstr(m.arg(1))
        return names.index(text) if text in names else 0xFFFFFFFF

    e.hook(0x6BD3C0, lookup, 3)
    bad = 0
    for text in ("Teeth", "might", "demon", "undead", "monsterset", "nothing", "", "17", "-3", "0"):
        e.w32(record + 0x10, 0x55555555)
        e.call(PARAM, 0x10, 0, 0, 0, ecx=e.put(text.encode() + b"\0"), edx=record, require_return=True)
        got, want = e.s32(record + 0x10), param_model(text, mutation)
        if got != want:
            bad += 1
            if mutation is None:
                print(f"param {text!r}: game {got} model {want}")
    return bad


def compare(rig, count, mutation=None):
    """How many runs differ between game.exe and the model."""
    rng, bad = random.Random(98), 0
    for index in range(count):
        groups, steps = build(rng, past=True)
        start = rng.choice((0, rng.randrange(1 << ROWS)))   # two of one group too, which no run gets to by itself
        got, want = rig.run(groups, steps, start), model(groups, steps, mutation, start)
        if got != want:
            bad += 1
            if mutation is None and bad <= 3:
                print(f"run {index}: groups {groups} steps {steps}: game {got} model {want}")
    return bad


def main():
    """Compare, prove the mutants are caught, or write the test's cases."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("inc",))
    parser.add_argument("--exe")
    parser.add_argument("--count", type=int, default=3000)
    parser.add_argument("--out")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig(args.exe)
    bad = compare(rig, args.count) + params(rig)
    if bad:
        sys.exit(f"FAIL: {bad} differ")
    if args.mode == "inc":
        rng = random.Random(62)
        lines = ["// Generated by tools/emu/gear_state.py inc: FUN_0055b800's case 0x62 and FUN_0056c740 from game.exe 1.14d.",
                 "// { eight States rows' groups, { a step (0 the gear's new sum, 1 a skill's state, 2 a shift back), its row, the sum }, the states after each }"]
        for _ in range(400):
            groups, steps = build(rng)
            masks, _marks = rig.run(groups, steps)
            text = ", ".join(f"{{ {step}, {row}, {value} }}" for step, row, value in steps)
            lines.append(f"{{ {{ {', '.join(map(str, groups))} }}, {{ {{ {text} }} }}, {{ {', '.join(map(str, masks))} }} }},")
        Path(args.out).write_text("\n".join(lines) + "\n", newline="\n")
        return
    print(f"ok: {args.count} runs of {STEPS} steps through FUN_0055b800 / FUN_0056c740, 10 params through FUN_006336a0")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = params(rig, name) if name in ("skill_last", "no_state") else compare(rig, 300, name)
            print(f"mutant {name}: {'caught' if caught else 'NOT CAUGHT'} ({caught})")
            if not caught:
                sys.exit(1)


if __name__ == "__main__":
    main()
