# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00626200's op 2 (the per-level stats) of game.exe 1.14d, against d2d's rules::add_per_level.

Run from tools/emu (game.exe at <D2_MPQ_DIR>/bin/game.exe; `gen` reads ItemStatCost.txt
from the MPQs, the other modes only game.exe):

    uv run python per_level_op.py gen 3000 1 > cases.tsv
    uv run python per_level_op.py game cases.tsv > game.txt
    ../../build/tests/test_per_level cases.tsv > d2d.txt && diff game.txt d2d.txt
    uv run python per_level_op.py inc cases.tsv > ../../tests/per_level_cases.inc
    uv run python per_level_op.py check 3000 1 --mutation-check

# gaps-runs: FUN_00626200

The paths run are op 2's (`0x6262bc..0x626328`), its recursion for the source's
total and the walk's end (an op byte of 0, `0x626278`); the other ops are not
exercised here. `FUN_00626200` (ECX the stat list, EDX `stat << 16 | param`, a
bare `RET`) starts from `FUN_00624fe0` (EAX the list, [key, row], `RET 8`: the
no-op sum, hooked: the target's raw total, the source's memory value) and, when
the row's +0x52 is set, walks the six-byte entries from +0xe0: the op base stat
at -2, the source at 0, the op at +2, its param at +3. For op 2, with the list's
unit type (+8) 0 or 1: `FUN_0045c4f0` (ECX a stat, the row or 0: run for real
on the fake table) gives the base's row, `FUN_00624f60` (EBX the list, EDI the
key, [row], `RET 4`: hooked, the level) its value, `SAR` by the base row's
ValShift (+0x18); over 0, the source's total (`FUN_00626200` again) not 0, adds
`(total * base) >> param` (`IMUL`, `SAR`) to the result.

`gen` takes ItemStatCost's op 2 rows (each with op base `level`) and draws, for
each case, a row, the source's value in d2d's units (the save's, the memory
value >> ValShift), a level and the target's raw total over the whole 32-bit
range, and the unit type (0 player, 1 monster, 4 item). A case line is
`source target param valshift value level raw type`; `game` and the d2d test
print `source value level raw type total` per case. The d2d test checks its own
table against each case's row first. `check` runs game.exe against the Python
model below on random rows (the base's ValShift too) and `--mutation-check`
requires each deliberate defect of the model to fail.
"""
import argparse
import random
import sys

from unicorn.x86_const import UC_X86_REG_EDI

import _stats_world as sw
from _stats_world import require, s32

TOTAL, RAW_SUM, BASE_VALUE = 0x626200, 0x624FE0, 0x624F60
LEVEL = 12
ROWS = 0x160
MUTATIONS = ("owner-any", "negative-base-allowed", "logical-shift", "no-wrap", "base-unshifted")
mutation = None


def model(source_memory, level, raw, param, owner, base_shift=0):
    """FUN_00626200 for a target with one op 2 entry, from its disassembly."""
    if owner not in (0, 1) and mutation != "owner-any":
        return s32(raw)
    base = s32(level) if mutation == "base-unshifted" else s32(level) >> base_shift
    if (base <= 0 and mutation != "negative-base-allowed") or s32(source_memory) == 0:
        return s32(raw)
    product = s32(source_memory) * base if mutation == "no-wrap" else s32(s32(source_memory) * base)
    added = (product & 0xFFFFFFFF) >> param if mutation == "logical-shift" else product >> param
    return s32(raw + added)


class Rig:
    """game.exe with a fake ItemStatCost table of ROWS rows, one stat list and the two hooks."""

    def __init__(self):
        """The machine, a table big enough for rows 216..250, the list and the hooks."""
        self.w = sw.World()
        machine = self.w.m
        self.w.rows = machine.alloc(ROWS * sw.ROW_SIZE)
        machine.w32(self.w.tables + 0xBCC, self.w.rows)
        machine.w32(self.w.tables + 0xBD4, ROWS)
        self.list = machine.alloc(sw.LIST_SIZE)
        self.raw = {}
        self.level = 0
        machine.hook(RAW_SUM, self.raw_sum, 2)
        machine.hook(BASE_VALUE, self.base_value, 1)

    def raw_sum(self, current):
        """FUN_00624fe0 stand-in: the stat's no-op sum from the case."""
        key = current.arg(0)
        require(key & 0xFFFF == 0, f"raw sum asked for a param: {key:#x}")
        return self.raw.get(key >> 16, 0) & 0xFFFFFFFF

    def base_value(self, current):
        """FUN_00624f60 stand-in: the base stat's value on the unit's own list (the level)."""
        key = current.mu.reg_read(UC_X86_REG_EDI)
        require(key == LEVEL << 16, f"op base asked for {key:#x}")
        return self.level & 0xFFFFFFFF

    def total(self, source, target, param, source_memory, level, raw, owner, base_shift=0):
        """Run FUN_00626200 for `target`, whose row has one op 2 entry from `source`."""
        w = self.w
        for row in (source, target, LEVEL):
            w.m.mu.mem_write(w.row(row), b"\0" * sw.ROW_SIZE)
        w.set_row(LEVEL, b18=base_shift)
        w.set_row(target, b52=1, wde=LEVEL, we0=source, be2=2, be3=param, be8=0)
        w.m.mu.mem_write(self.list, b"\0" * sw.LIST_SIZE)
        w.m.w32(self.list + 8, owner)
        self.raw = {target: raw, source: source_memory}
        self.level = level
        value, _ = w.run(TOTAL, ecx=self.list, edx=target << 16, nstack=0)
        return s32(value)


def op2_rows():
    """ItemStatCost's op 2 rows: (source, target, param, source ValShift), from the MPQs."""
    import emu
    from pathlib import Path
    machine = emu.Emu(str(Path(emu.data_path()) / "bin" / "game.exe"))
    text = machine.mpq_file("data\\global\\excel\\ItemStatCost.txt").decode("latin-1")
    lines = [line.rstrip("\r") for line in text.split("\n") if line.strip("\r")]
    head = lines[0].split("\t")
    table = [dict(zip(head, line.split("\t"), strict=False)) for line in lines[1:]]
    ids = {row["Stat"]: int(row["ID"]) for row in table if row.get("ID")}
    rows = []
    for row in table:
        if row.get("op") != "2":
            continue
        require(row["op base"] == "level" and not row["op stat2"] and not row["op stat3"], f"unexpected op 2 row {row['Stat']}")
        rows.append((int(row["ID"]), ids[row["op stat1"]], int(row["op param"]), int(row["ValShift"] or 0)))
    return rows


def draw(rng, low, high):
    """A value in [low, high], edges and small values often."""
    return rng.choice((low, high, 0, 1, -1, rng.randint(-300, 300), rng.randint(low, high)))


def gen(count, seed):
    """`count` case lines over ItemStatCost's op 2 rows."""
    rng = random.Random(seed)
    rows = op2_rows()
    for _ in range(count):
        source, target, param, shift = rng.choice(rows)
        value = draw(rng, -(1 << (31 - shift)), (1 << (31 - shift)) - 1)   # its memory value << ValShift stays a dword
        level = rng.choice((1, 9, 10, 99, rng.randint(1, 99), draw(rng, -(1 << 31), (1 << 31) - 1)))
        raw = draw(rng, -(1 << 31), (1 << 31) - 1)
        owner = rng.choice((0, 0, 1, 1, 4))
        print(source, target, param, shift, value, level, raw, owner, sep="\t")


def read_cases(path):
    """The case lines as tuples of ints."""
    with open(path, encoding="ascii") as handle:
        return [tuple(int(word) for word in line.split()) for line in handle if line.strip()]


def game(path):
    """game.exe's total for each case."""
    rig = Rig()
    for source, target, param, shift, value, level, raw, owner in read_cases(path):
        total = rig.total(source, target, param, value << shift, level, raw, owner)
        print(source, value, level, raw, owner, total, sep="\t")


def inc(path):
    """The cases and game.exe's totals as C++ rows for tests/per_level_cases.inc."""
    rig = Rig()
    print("// Generated by tools/emu/per_level_op.py inc (FUN_00626200 op 2 in game.exe 1.14d); do not edit.")
    print("// source, target, param, valshift, value, level, raw, unit type, game.exe's total")
    for source, target, param, shift, value, level, raw, owner in read_cases(path):
        total = rig.total(source, target, param, value << shift, level, raw, owner)
        print(f"{{ {source}, {target}, {param}, {shift}, {value}, {level}, {raw}, {owner}, {total} }},")


def check(count, seed):
    """game.exe against the model on random rows; the number of cases that differ."""
    rng = random.Random(seed)
    rig = Rig()
    bad = 0
    for _ in range(count):
        source, target = rng.sample(range(13, ROWS), 2)
        param, base_shift = rng.randint(0, 8), rng.choice((0, 0, 1, 8))
        memory = draw(rng, -(1 << 31), (1 << 31) - 1)
        level = draw(rng, -(1 << 31), (1 << 31) - 1)
        raw = draw(rng, -(1 << 31), (1 << 31) - 1)
        owner = rng.choice((0, 1, 2, 3, 4, 5))
        if rig.total(source, target, param, memory, level, raw, owner, base_shift) != model(memory, level, raw, param, owner, base_shift):
            bad += 1
    return bad


def main():
    """Parse the mode and run it."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("mode", choices=("gen", "game", "inc", "check"))
    parser.add_argument("args", nargs="*")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    if options.mode == "gen":
        gen(int(options.args[0]), int(options.args[1]))
    elif options.mode in ("game", "inc"):
        (game if options.mode == "game" else inc)(options.args[0])
    else:
        count, seed = int(options.args[0]), int(options.args[1])
        bad = check(count, seed)
        print(f"model: {count - bad}/{count} cases match")
        require(bad == 0, "game.exe and the model differ")
        if options.mutation_check:
            for name in MUTATIONS:
                mutation = name
                caught = check(count, seed)
                print(f"mutation {name}: {caught} cases differ")
                require(caught > 0, f"mutation {name} not caught")
            mutation = None
    return 0


if __name__ == "__main__":
    sys.exit(main())
