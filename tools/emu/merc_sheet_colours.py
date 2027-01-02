#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Hireling screen value colours (FUN_0048a990) against stock game.exe 1.14d.

    uv run python merc_sheet_colours.py --exe /path/to/Game.exe --mutation-check
    uv run python merc_sheet_colours.py --exe /path/to/Game.exe gen 3000 1 > /tmp/merc.txt
    uv run python merc_sheet_colours.py --exe /path/to/Game.exe game /tmp/merc.txt | tr -d '\\r' > /tmp/merc_game.txt
    uv run python merc_sheet_colours.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/merc_sheet_colours_cases.inc

A case line (31 integers):

    DIFF BASE_LIFE MAX_LIFE ARMOR_DEF WEAPON_MIN BLUE RED
      S0 S2 S18 S21 S25 S31 S39 S40 S41 S42 S43 S44 S45 S46
      S48 S49 S50 S51 S52 S53 S54 S55 S57 S58

BLUE packs the five blue state-set bits (bit 0 armblue, 1 rfblue, 2 rlblue,
3 rcblue, 4 rpblue). RED packs the four red state-set bits (bit 0 rfred,
1 rlred, 2 rcred, 3 rpred). Output is the 12 colours drawn by FUN_0048a990 in
screen order: experience, level, next, strength, dexterity, damage, defense,
fire, cold, lightning, poison, life.

Run unhooked: FUN_0048a990, FUN_004a7080, FUN_00611d30, FUN_00624b90,
FUN_00624ed0, FUN_00624f60, FUN_006253b0, FUN_00625480, FUN_00625bb0,
FUN_00625d10, FUN_0063a130, and all nine state-set checks
FUN_0063a550..FUN_0063a670.
Hooked (UI/non-colour sinks): font/format/measure/draw (0x502ef0, 0x413a40,
0x526320, 0x525fb0, 0x502520, 0x501820, 0x502320), defense getter (0x6223f0),
hp/class/expansion/difficulty getters (0x451f50, 0x479080, 0x464820, 0x451f60,
0x44dcc0, 0x44dcd0).
"""
# gaps-runs: 0x48a990 0x4a7080 0x611d30 0x624b90 0x624ed0 0x624f60 0x6253b0
# gaps-runs: 0x625480 0x625bb0 0x625d10 0x63a130 0x63a550 0x63a570 0x63a590
# gaps-runs: 0x63a5b0 0x63a5d0 0x63a610 0x63a630 0x63a650 0x63a670
import random
import struct
import sys

import emu

STAT_IDS = (0, 2, 18, 21, 25, 31, 39, 40, 41, 42, 43, 44, 45, 46, 48, 49, 50, 51, 52, 53, 54, 55, 57, 58)
PENALTIES = (0, -40, -100)
# (sgptDataTables offset, bit index in the mock States bitmask)
BLUE_STATES = ((0x118, 0), (0x11C, 1), (0x124, 2), (0x120, 3), (0x128, 4))
RED_STATES = ((0x134, 6), (0x13C, 7), (0x138, 8), (0x140, 9))
STATE_DWORDS = 6
STAT_COUNT = 360

MUTANTS = {
    "base > blue colour": (0x48A9FD, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "base < red colour": (0x48AA0B, b"\xc7\x45\xfc\x01\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "life blue colour": (0x48AAE9, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "dmg% > 0 blue colour": (0x48AB27, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "dmg% < 0 red colour": (0x48AB32, b"\xc7\x45\xfc\x01\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "fire elem colour 1": (0x48AC9B, b"\xc7\x45\xa0\x01\x00\x00\x00", b"\xc7\x45\xa0\x03\x00\x00\x00"),
    "ltng elem colour 9": (0x48ACB0, b"\xc7\x45\xac\x09\x00\x00\x00", b"\xc7\x45\xac\x01\x00\x00\x00"),
    "pois elem colour 2": (0x48AD93, b"\xc7\x45\xfc\x02\x00\x00\x00", b"\xc7\x45\xfc\x03\x00\x00\x00"),
    "def armblue colour 3": (0x48ADE4, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rf blue colour 3": (0x48AE33, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rf red colour 1": (0x48AE44, b"\xc7\x45\xfc\x01\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rl blue colour 3": (0x48AE5B, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rl red colour 1": (0x48AE6C, b"\xc7\x45\xfc\x01\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rc blue colour 3": (0x48AE83, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rc red colour 1": (0x48AE94, b"\xc7\x45\xfc\x01\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rp blue colour 3": (0x48AEAB, b"\xc7\x45\xfc\x03\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "rp red colour 1": (0x48AEBC, b"\xc7\x45\xfc\x01\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "res cap 95": (0x48AF0A, b"\xbf\x5f\x00\x00\x00", b"\xbf\x5e\x00\x00\x00"),
    "res floor -100": (0x48AF16, b"\xb9\x9c\xff\xff\xff", b"\xb9\x7f\x00\x00\x00"),
    "res cap gold 4": (0x48AF3B, b"\xc7\x45\xfc\x04\x00\x00\x00", b"\xc7\x45\xfc\x03\x00\x00\x00"),
    "res neg red 1": (0x48AF49, b"\xc7\x45\xfc\x01\x00\x00\x00", b"\xc7\x45\xfc\x02\x00\x00\x00"),
    "state armblue offset": (0x63A559, b"\x8b\x98\x18\x01\x00\x00", b"\x8b\x98\x1c\x01\x00\x00"),
    "state rfblue offset": (0x63A579, b"\x8b\x98\x1c\x01\x00\x00", b"\x8b\x98\x20\x01\x00\x00"),
    "state rcblue offset": (0x63A599, b"\x8b\x98\x20\x01\x00\x00", b"\x8b\x98\x24\x01\x00\x00"),
    "state rlblue offset": (0x63A5B9, b"\x8b\x98\x24\x01\x00\x00", b"\x8b\x98\x28\x01\x00\x00"),
    "state rpblue offset": (0x63A5D9, b"\x8b\x98\x28\x01\x00\x00", b"\x8b\x98\x34\x01\x00\x00"),
    "state rfred offset": (0x63A619, b"\x8b\x98\x34\x01\x00\x00", b"\x8b\x98\x38\x01\x00\x00"),
    "state rcred offset": (0x63A639, b"\x8b\x98\x38\x01\x00\x00", b"\x8b\x98\x3c\x01\x00\x00"),
    "state rlred offset": (0x63A659, b"\x8b\x98\x3c\x01\x00\x00", b"\x8b\x98\x40\x01\x00\x00"),
    "state rpred offset": (0x63A679, b"\x8b\x98\x40\x01\x00\x00", b"\x8b\x98\x18\x01\x00\x00"),
}


def gen(count, seed):
    """Generate random Hireling sheet cases hitting every colour rule and state bit."""
    rng = random.Random(seed)
    for idx in range(count):
        diff = rng.choice((0, 1, 2))
        base_life = rng.choice((50, 100, 250, 1000))
        max_life = base_life + rng.choice((0, 0, 25, 200))
        armor_def = rng.choice((0, 0, 20, 100))
        weapon_min = rng.choice((0, 0, 1, 15))
        blue = rng.randrange(32) if rng.random() < 0.6 else 0
        red = rng.randrange(16) if rng.random() < 0.6 else 0
        stats = []
        for sid in STAT_IDS:
            if sid in (0, 2, 21, 31):
                stats.append(rng.choice((-5, 0, 0, 0, 10, 40)))
            elif sid in (18, 25):
                stats.append(rng.choice((-20, 0, 0, 0, 15, 100)))
            elif sid in (39, 41, 43, 45):
                stats.append(rng.choice((-40, 0, 20, 60, 75, 95, 120, 175, 200)))
            elif sid in (40, 42, 44, 46):
                stats.append(rng.choice((-10, 0, 0, 5, 15, 20, 30)))
            else:
                stats.append(rng.choice((0, 0, 0, 0, 0, 1, 12)))
        # Ensure extreme negative resist vs negative max_res edge case is occasionally sampled
        if idx % 60 == 0:
            stats[STAT_IDS.index(39)] = -150
            stats[STAT_IDS.index(40)] = -200
        elif idx % 60 == 1:
            stats[STAT_IDS.index(41)] = 95 + (-PENALTIES[diff])
            stats[STAT_IDS.index(42)] = 25
        elif idx % 60 == 2:
            stats[STAT_IDS.index(43)] = 94 + (-PENALTIES[diff])
            stats[STAT_IDS.index(44)] = 25
        yield " ".join(map(str, (diff, base_life, max_life, armor_def, weapon_min, blue, red, *stats)))


class Harness:
    """Mock unit, stat list, States bitmasks, ItemStatCost, and UI sinks for FUN_0048a990."""

    def __init__(self, exe=None, mutant=None):
        """Set up memory and hooks once for all cases."""
        e = self.e = emu.Emu(exe=exe)
        if mutant:
            addr, old, new = mutant
            if e.read(addr, len(old)) != old:
                raise SystemExit(f"{addr:#x}: not the bytes expected")
            e.mu.mem_write(addr, new)
            e.mu.ctl_remove_cache(addr, addr + len(new))

        self.unit = e.alloc(0x100)
        self.stat_list = e.alloc(0x80)
        self.base_buf = e.alloc(8 * 32)
        self.full_buf = e.alloc(8 * 32)
        self.state_bits = e.alloc(4 * STATE_DWORDS)
        self.tables = e.alloc(0xC00)
        self.stat_cost = e.alloc(0x144 * STAT_COUNT)
        self.diff_table = e.alloc(0x58 * 3)
        for index, penalty in enumerate(PENALTIES):
            e.mu.mem_write(self.diff_table + 0x58 * index, struct.pack("<i", penalty))

        e.w32(0x744304, self.tables)
        e.w32(0x96C8AC, self.diff_table)
        e.w32(0x96C8B0, 3)
        tables_view = e.view("data_tables", self.tables)
        tables_view.state_count = STATE_DWORDS * 32
        e.w32(self.tables + 0xBCC, self.stat_cost)
        tables_view.stat_count = STAT_COUNT

        for off, bit in BLUE_STATES + RED_STATES:
            mask = e.alloc(4 * STATE_DWORDS)
            e.w32(mask + 4 * (bit // 32), 1 << (bit % 32))
            e.w32(self.tables + off, mask)

        unit_view = e.view("unit", self.unit)
        unit_view.type = 1
        unit_view.stat_list = self.stat_list
        stat_list_view = e.view("stat_list", self.stat_list)
        stat_list_view.flags = 0x80000000
        e.w32(self.stat_list + 0x58, self.state_bits)

        self.diff = 0
        self.defense = 0
        self.colours = []

        e.hook(0x502EF0, lambda engine: 0, 0)     # set_font
        e.hook(0x413A40, lambda engine: 0, 0)     # snprintf (cdecl)
        e.hook(0x526320, lambda engine: 0, 1)     # utf8_to_units
        e.hook(0x525FB0, lambda engine: 0, 3)     # format_int_commas
        e.hook(0x502520, lambda engine: 0, 1)     # text_measure
        e.hook(0x501820, lambda engine: 0, 0)     # text_width
        e.hook(0x451F50, lambda engine: 0, 0)
        e.hook(0x479080, lambda engine: 100, 0)
        e.hook(0x464820, lambda engine: 1, 0)
        e.hook(0x451F60, lambda engine: 0x10F, 0)
        e.hook(0x44DCC0, lambda engine: 1, 0)     # is_expansion
        e.hook(0x44DCD0, lambda engine: self.diff, 0)
        e.hook(0x6223F0, lambda engine: self.defense, 1)

        def draw_sink(engine):
            self.colours.append(engine.arg(1))
            return 0

        e.hook(0x502320, draw_sink, 3)

    def write_stats(self, buf, entries):
        """Write sorted (stat_id, value) pairs into a stat array buffer."""
        raw = bytearray()
        for stat_id, value in sorted(entries, key=lambda pair: pair[0]):
            raw += struct.pack("<Ii", stat_id << 16, value)
        self.e.mu.mem_write(buf, bytes(raw))
        return len(entries)

    def run(self, case):
        """Execute FUN_0048a990 for one case line and return its 12 colours."""
        f = list(map(int, case.split()))
        diff, base_life, max_life, armor_def, weapon_min, blue, red = f[:7]
        gear = dict(zip(STAT_IDS, f[7:], strict=True))
        self.diff = diff
        self.defense = armor_def + gear[31]

        base_entries = [(7, base_life << 8)]
        full_entries = {7: max_life << 8}
        for sid, val in gear.items():
            full_entries[sid] = val
        full_entries[21] = weapon_min + gear[21]
        full_entries[31] = armor_def + gear[31]
        # 0x48a990 reads stat 0x3b (poison length) and 0x146 (poison count) when 57/58 != 0
        full_entries[0x3B] = 0
        full_entries[0x146] = 0

        e = self.e
        base_n = self.write_stats(self.base_buf, base_entries)
        full_n = self.write_stats(self.full_buf, list(full_entries.items()))
        e.w32(self.stat_list + 0x24, self.base_buf)
        e.mu.mem_write(self.stat_list + 0x28, struct.pack("<h", base_n))
        e.w32(self.stat_list + 0x48, self.full_buf)
        e.mu.mem_write(self.stat_list + 0x4C, struct.pack("<h", full_n))

        bits = 0
        for index, (_, bit) in enumerate(BLUE_STATES):
            if blue & (1 << index):
                bits |= 1 << bit
        for index, (_, bit) in enumerate(RED_STATES):
            if red & (1 << index):
                bits |= 1 << bit
        e.mu.mem_write(self.state_bits, bytes(4 * STATE_DWORDS))
        e.w32(self.state_bits, bits)

        self.colours.clear()
        e.call(0x48A990, regs={"ebx": self.unit}, require_return=True)
        if len(self.colours) != 12:
            raise RuntimeError(f"expected 12 colours, got {len(self.colours)}")
        return " ".join(map(str, self.colours))


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    harness = Harness(exe, mutant)
    for case in cases:
        yield harness.run(case)


def main():
    """CLI: --mutation-check | gen N SEED | game CASES | inc N SEED, with --exe GAME."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        if at + 1 >= len(args):
            raise SystemExit("merc_sheet_colours.py: --exe requires a path")
        exe = args[at + 1]
        del args[at : at + 2]
    if args == ["--mutation-check"]:
        cases = list(gen(3000, 5))
        base = list(answers(cases, exe))
        print(f"ok: {len(cases)} cases, {len(set(base))} different answers")
        for what, mutant in MUTANTS.items():
            wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base, strict=True))
            if not wrong:
                raise SystemExit(f"merc_sheet_colours.py: mutant '{what}' was not caught")
            print(f"caught: {what}: {wrong} cases")
    elif len(args) == 3 and args[0] == "gen":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("merc_sheet_colours.py: gen count must be positive")
        print("\n".join(gen(count, int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.strip() for line in file if line.strip()], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("merc_sheet_colours.py: inc count must be positive")
        cases = list(gen(count, int(args[2])))
        rows = list(zip(cases, answers(cases, exe), strict=True))
        print(f"// tools/emu/merc_sheet_colours.py inc {args[1]} {args[2]}: a case line, then game.exe's answer.")
        for case, answer in rows:
            print(f'    {{ "{case}", "{answer}" }},')
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
