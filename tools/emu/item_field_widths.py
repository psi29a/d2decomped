# SPDX-License-Identifier: GPL-3.0-or-later
"""Check an item's defence, durability and socket widths (FUN_0062cbe0) in stock game.exe 1.14d.

Runs FUN_0062cbe0's own block 0x62d2ef..0x62d82f (ESI the item, EDI and
[EBP+0xc] the bit reader, [EBP+0x1c] the save version) over a planted
ItemStatCost (rows 31, 72, 73 and 194 at *(0x744304)+0xbcc, 0x144 a row,
the row count at +0xbd4). The bit reader (FUN_00411020) is hooked: it logs
each width asked for and hands back the case's raw value. The type test
(FUN_00629bb0: 0x32 armour, 0x2d weapon, 4 gold), the stat list
(FUN_00627260), the Items record (FUN_006335f0), the weapon's base damage
calls (FUN_00627e70, FUN_0062a8d0, FUN_006253b0), stackable
(FUN_006289f0) and the socket count's setter (FUN_0062be00) are hooked
too. Each case is diffed against a line-for-line copy of d2d's
detail::field_width (components/d2s/d2s_items.hpp) and the reads its
detail::item makes; test_d2s_item_field_widths checks d2d against the
frozen cases.

Domain: Save Bits 1..31 in every planted row. A row with no Save Bits is
d2d's fallback to 1.14d's widths (synthetic tables without the row), not
a game.exe path, so it isn't generated. Versions 0x5c..0x61 (FUN_0056a090
takes 0x5c up). Not stackable: the quantity's fixed 9 bits aren't a row's.

Run: .venv/bin/python item_field_widths.py [--mutation-check] [check [cases [seed]]]
     .venv/bin/python item_field_widths.py inc --out ../../tests/item_field_widths_cases.inc
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
START, END = 0x62D2EF, 0x62D82F
READ_BITS, IS_TYPE, SET_STAT, ITEMS_RECORD = 0x411020, 0x629BB0, 0x627260, 0x6335F0
QUALITY, ETHEREAL, GET_STAT, STACKABLE, SET_SOCKETS = 0x627E70, 0x62A8D0, 0x6253B0, 0x6289F0, 0x62BE00
TABLES_POINTER, RECORD_SIZE = 0x744304, 0x144
ARMOUR_CLASS, DURABILITY, MAX_DURABILITY, NUM_SOCKETS = 31, 72, 73, 194
ROWS = (ARMOUR_CLASS, DURABILITY, MAX_DURABILITY, NUM_SOCKETS)
ARMOUR, WEAPON, OTHER = 0, 1, 2
mutation = None


class Mismatch(Exception):
    """Stock execution disagreed with d2d's field_width."""


def require(condition, message):
    """Raise Mismatch with `message` unless `condition` holds."""
    if not condition:
        raise Mismatch(message)


def field_width(rows, row, version):
    """d2d's detail::field_width: (bits, add) for `row` in a save of `version`."""
    bits, add, bits_109, add_109 = rows[row]
    if version < 0x5D and mutation != "no_109_columns":
        bits, add = bits_109, add_109
    if mutation == "fixed_defence" and row == ARMOUR_CLASS:
        bits, add = 11, 10
    if row == DURABILITY and version < (0x5D if mutation == "durability_8_below_0x5d" else 0x60):
        bits = 8
    elif row == DURABILITY and mutation == "fixed_durability":
        bits, add = 9, 0
    if row == NUM_SOCKETS and mutation != "socket_add":
        add = 0
    return bits, add


def model(rows, version, kind, socketed, raws):
    """The reads d2d's detail::item makes: [(row, width)], and the values (defence, max, durability, sockets)."""
    reads, values = [], {}
    raw = dict(zip(ROWS, raws))

    def take(row):
        bits, add = field_width(rows, row, version)
        reads.append((row, bits))
        values[row] = raw[row] - add

    if kind == ARMOUR:
        take(ARMOUR_CLASS)
    if kind in (ARMOUR, WEAPON):
        take(MAX_DURABILITY)
        if values[MAX_DURABILITY]:
            take(DURABILITY)
    if socketed:
        take(NUM_SOCKETS)
    return reads, values


class Runner:
    """game.exe's block on one emulator, its callees hooked."""

    def __init__(self, exe):
        """Load game.exe, hook the block's callees, make the item, its data, the frame and the tables."""
        self.machine = emu.Emu(exe=exe)
        machine = self.machine
        self.kind, self.queue, self.reads, self.stats, self.sockets = OTHER, [], [], {}, None

        def read_bits(current):
            """FUN_00411020(reader, count): logs the count, returns the next raw value."""
            count = current.arg(1)
            self.reads.append(count)
            return self.queue.pop(0) if self.queue else 0

        def is_type(current):
            """FUN_00629bb0(item, type): the case's kind."""
            wanted = current.arg(1)
            return int((wanted == 0x32 and self.kind == ARMOUR) or (wanted == 0x2D and self.kind == WEAPON))

        def set_stat(current):
            """FUN_00627260(item, stat, value, param): into the dict."""
            self.stats[current.arg(1)] = struct.unpack("<i", struct.pack("<I", current.arg(2)))[0]
            return 0

        def set_sockets(current):
            """FUN_0062be00(item, count)."""
            self.sockets = current.arg(1)
            return 0

        machine.hook(READ_BITS, read_bits, 2)
        machine.hook(IS_TYPE, is_type, 2)
        machine.hook(SET_STAT, set_stat, 4)
        machine.hook(SET_SOCKETS, set_sockets, 2)
        self.record = machine.alloc(0x200)
        machine.hook(ITEMS_RECORD, lambda current: self.record, 1)
        machine.hook(QUALITY, lambda current: 2, 1)
        machine.hook(ETHEREAL, lambda current: 0, 1)
        machine.hook(GET_STAT, lambda current: 0, 3)
        machine.hook(STACKABLE, lambda current: 0, 1)
        self.item_data = machine.alloc(0x100)
        self.item = machine.alloc(0x100)
        machine.w32(self.item, 4)                       # a unit of type 4, an item
        machine.w32(self.item + 0x14, self.item_data)
        self.reader = machine.alloc(0x40)
        self.frame = machine.alloc(0x100) + 0x80
        self.tables = machine.alloc(0xC00)
        self.cost = machine.alloc(RECORD_SIZE * (NUM_SOCKETS + 1))
        machine.w32(self.tables + 0xBCC, self.cost)
        machine.w32(self.tables + 0xBD4, NUM_SOCKETS + 1)
        machine.w32(TABLES_POINTER, self.tables)

    def run(self, rows, version, kind, socketed, raws):
        """The block on one case: [(row, width)] in read order, and the values set."""
        machine = self.machine
        for row in ROWS:
            bits, add, bits_109, add_109 = rows[row]
            base = self.cost + row * RECORD_SIZE
            machine.mu.mem_write(base + 0x19, bytes((bits, bits_109)))
            machine.w32(base + 0x1C, add)
            machine.w32(base + 0x20, add_109)
        machine.w32(self.item_data + 0x18, 0x800 if socketed else 0)
        machine.w32(self.frame + 0xC, self.reader)
        machine.w32(self.frame + 0x10, 1)
        machine.w32(self.frame + 0x1C, version)
        self.kind, self.reads, self.stats, self.sockets = kind, [], {}, None
        # The raw values in the order the model reads them; a different order shows as different widths.
        expected, _ = model(rows, version, kind, socketed, raws)
        raw = dict(zip(ROWS, raws))
        self.queue = [raw[row] for row, _ in expected]
        machine.mu.reg_write(UC_X86_REG_ESP, emu.STACK + emu.STACK_SIZE - 0x1000)
        machine.mu.reg_write(UC_X86_REG_EBP, self.frame)
        machine.mu.reg_write(UC_X86_REG_ESI, self.item)
        machine.mu.reg_write(UC_X86_REG_EDI, self.reader)
        machine.mu.emu_start(START, END)
        values = {row: self.stats[stat] for row, stat in ((ARMOUR_CLASS, 0x1F), (MAX_DURABILITY, 0x49), (DURABILITY, 0x48)) if stat in self.stats}
        if self.sockets is not None:
            values[NUM_SOCKETS] = self.sockets
        return self.reads, values


def cases(count, seed):
    """Random rows (Save Bits 1..31, adds up to 4096, 1.14d's own among them), versions, kinds and raw values."""
    rng = random.Random(seed)
    vanilla = {ARMOUR_CLASS: (11, 10, 10, 10), DURABILITY: (9, 0, 8, 0), MAX_DURABILITY: (8, 0, 8, 0), NUM_SOCKETS: (4, 0, 4, 0)}

    def bits():
        return rng.choice((1, 4, 8, 9, 10, 11, 12, 15, 16, 24, 31)) if rng.random() < 0.6 else rng.randint(1, 31)

    def add():
        return rng.choice((0, 0, 1, 10, 90, 150, 500)) if rng.random() < 0.6 else rng.randrange(4097)

    for _ in range(count):
        rows = dict(vanilla) if rng.random() < 0.15 else {row: (bits(), add(), bits(), add()) for row in ROWS}
        version = rng.choice((0x5C, 0x5D, 0x5E, 0x5F, 0x60, 0x61))
        kind = rng.choice((ARMOUR, ARMOUR, WEAPON, WEAPON, OTHER))
        socketed = rng.random() < 0.5
        raws = []
        for row in ROWS:
            # Fits the column this version reads (1.09's below 0x5d, durability 8 bits below 0x60),
            # whatever the mutation. Max durability sometimes its add: a zero, no durability.
            width = rows[row][0] if version >= 0x5D else rows[row][2]
            if row == DURABILITY and version < 0x60:
                width = 8
            row_add = rows[row][1] if version >= 0x5D else rows[row][3]
            zero = row == MAX_DURABILITY and rng.random() < 0.15 and row_add < (1 << width)
            raws.append(row_add if zero else rng.randrange(1 << width))
        yield rows, version, kind, socketed, tuple(raws)


def check(exe, count, seed):
    """Diff `count` random cases; returns the count."""
    runner = Runner(exe)
    for rows, version, kind, socketed, raws in cases(count, seed):
        widths, values = runner.run(rows, version, kind, socketed, raws)
        expected_reads, expected_values = model(rows, version, kind, socketed, raws)
        require(widths == [width for _, width in expected_reads] and values == expected_values,
                f"rows {rows} version {version:#x} kind {kind} socketed {socketed} raws {raws}: "
                f"game.exe {widths} {values}, d2d {expected_reads} {expected_values}")
    return count


def write_inc(exe, out, count, seed):
    """Freeze game.exe's answers as tests/item_field_widths_cases.inc, after a passing check."""
    runner = Runner(exe)
    lines = ["// Stock game.exe 1.14d, FUN_0062cbe0 0x62d2ef..0x62d82f; generated by tools/emu/item_field_widths.py inc.",
             "// version, kind (0 armour, 1 weapon, 2 neither), socketed; rows 31, 72, 73, 194 as { save bits, save add,",
             "// 1.09 bits, 1.09 add }; raws 31, 73, 72, 194; game.exe's widths 31, 73, 72, 194 (0 not read); defence, max",
             "// durability, durability, sockets (0 where not read)"]
    for rows, version, kind, socketed, raws in cases(count, seed):
        widths, values = runner.run(rows, version, kind, socketed, raws)
        expected_reads, _ = model(rows, version, kind, socketed, raws)
        by_row = {row: width for (row, _), width in zip(expected_reads, widths)}
        row_text = ", ".join("{ " + ", ".join(str(v) for v in rows[row]) + " }" for row in ROWS)
        raw = dict(zip(ROWS, raws))
        lines.append(f"    {{ {version:#x}, {kind}, {int(socketed)}, {{ {row_text} }}, "
                     f"{{ {raw[ARMOUR_CLASS]}, {raw[MAX_DURABILITY]}, {raw[DURABILITY]}, {raw[NUM_SOCKETS]} }}, "
                     f"{{ {by_row.get(ARMOUR_CLASS, 0)}, {by_row.get(MAX_DURABILITY, 0)}, {by_row.get(DURABILITY, 0)}, {by_row.get(NUM_SOCKETS, 0)} }}, "
                     f"{{ {values.get(ARMOUR_CLASS, 0)}, {values.get(MAX_DURABILITY, 0)}, {values.get(DURABILITY, 0)}, {values.get(NUM_SOCKETS, 0)} }} }},")
    Path(out).write_text("\n".join(lines) + "\n")


def main():
    """Check the block against the model, write the fixture, or (asked) show each planted defect is caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="check")
    parser.add_argument("cases", nargs="?", type=int, default=20000)
    parser.add_argument("seed", nargs="?", type=int, default=1)
    parser.add_argument("--exe")
    parser.add_argument("--out")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or str(Path(emu.data_path()) / "bin" / "game.exe")
    require(hashlib.sha256(Path(exe).read_bytes()).hexdigest() == GAME_SHA256,
            "requires stock game.exe 1.14d (1.14.3.71)")
    if options.mode == "inc":
        check(exe, options.cases, options.seed)
        write_inc(exe, options.out, 600, 7)
        print(f"wrote {options.out}")
        return
    print(f"ok: {check(exe, options.cases, options.seed)} FUN_0062cbe0 item field width cases")
    if options.mutation_check:
        global mutation
        for defect in ("fixed_defence", "fixed_durability", "durability_8_below_0x5d", "socket_add", "no_109_columns"):
            mutation = defect
            try:
                check(exe, options.cases, options.seed)
            except Mismatch:
                print(f"mutation {defect}: failed as required")
            else:
                raise RuntimeError(f"mutation {defect} was not detected")
        mutation = None


if __name__ == "__main__":
    main()
