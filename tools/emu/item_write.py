# SPDX-License-Identifier: GPL-3.0-or-later
"""A save's item record (FUN_0062fff0) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_write.py [cases [seed]]
    .venv/bin/python item_write.py inc --out ../../tests/item_write_cases.inc

# gaps-runs: 0062fff0 0062a900 00410eb0

Boots game.exe's own tables (drlg.boot), builds item units by hand (the unit,
its item data, a static path) and has the real FUN_0062fff0 write each through
the real bit writer with is_save 1. The stat lists are hooked: base stats
(FUN_006253b0), values (FUN_00625480), an item's lists by state
(FUN_006257d0 / FUN_00625790), a list's entries (FUN_00625c90) and one of
them (FUN_00625d00); so are the runeword row (FUN_0062bed0) and the socket
fillers' chain (FUN_0063b2c0, FUN_0063dfa0) that FUN_0062a900 counts.

The cases cover each quality from 0 to 9, values too big and too small for their
width, runs (17/18, 48/49, 50/51, 52/53, 54..56, 57..59) with partners missing,
zeros, runewords, sets, realm data and names. test_d2s_item_write writes
the same items with d2d's detail::write_item and wants the same bytes from the
item version (bit 48) on. ItemStatCost's rows and the item sets go in the .inc:
the test needs no game data.
"""
import argparse
import random
import struct

import drlg

WRITE, INIT, USED = 0x62FFF0, 0x410E40, 0x410E90
TABLES = 0x744304
SET_STATES = 0x6E90B8
ARMOUR, WEAPON, STACK, CHARM, PART, BOOK, PICTURED, INVENTORY = (1 << bit for bit in range(8))
CODES = ("cap", "qui", "tow", "hax", "lsd", "jav", "aqv", "rin", "amu", "jew", "cm1", "cm3", "tbk", "ibk", "hrt", "vip")
PLAIN_STATS = (0, 1, 2, 3, 7, 9, 16, 19, 21, 22, 27, 31, 39, 41, 74, 80, 83, 91, 93, 97, 99, 107, 126, 127, 138, 188, 201, 204, 214)
RUN_STATS = (17, 18, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59)
STATS = PLAIN_STATS + RUN_STATS + (72, 73, 194, 326)


class Game:
    """game.exe with its tables, and the lists of the item being written."""

    def __init__(self):
        self.machine = machine = drlg.boot()
        self.tables = machine.r32(TABLES)
        self.base, self.lists, self.fillers = {}, {}, 0
        machine.hook(0x6253B0, lambda e: self.base.get(e.arg(1), 0), 3)
        machine.hook(0x625480, lambda e: self.base.get(e.arg(1), 0), 3)
        machine.hook(0x6257D0, lambda e: self.list_of(e.arg(1)), 3)
        machine.hook(0x625790, lambda e: self.list_of(e.arg(1)), 3)
        machine.hook(0x625C90, self.copy_list, 3)
        machine.hook(0x625D00, self.value_in, 3)
        machine.hook(0x62BED0, lambda e: self.runeword, 1)
        machine.hook(0x63B2C0, lambda e: self.fillers, 1)
        machine.hook(0x63DFA0, lambda e: e.arg(0) - 1, 1)
        self.runeword = machine.alloc(0x100)
        self.states = [machine.r32(SET_STATES + 4 * index) for index in range(5)]
        rows = machine.r32(self.tables + 0xBCC)
        self.shifts = {stat: machine.read(rows + stat * 0x144 + 0x18, 1)[0] for stat in STATS}   # ValShift: d2d keeps the shifted value
        self.codes = {}
        for row in range(700):
            record = machine.call(0x6335F0, row)
            if not record:
                break
            self.codes.setdefault(machine.read(record + 0x80, 4).decode("latin-1").strip(), row)
        affixes = machine.call(0x633ED0)
        first, prefixes, auto = (machine.r32(affixes + offset) for offset in (4, 0xC, 0x10))
        self.prefix_base, self.auto_base = (prefixes - first) // 0x90, (auto - first) // 0x90

    def list_of(self, state):
        return state + 1 if state in self.lists else 0

    def copy_list(self, machine):
        entries = self.lists[machine.arg(0) - 1]
        for index, (stat, param, value) in enumerate(entries):
            machine.mu.mem_write(machine.arg(1) + 8 * index, struct.pack("<HHi", param, stat, value << self.shifts[stat]))
        return len(entries)

    def value_in(self, machine):
        entries = self.lists[machine.arg(0) - 1]
        return next((value for stat, param, value in entries if (stat, param) == (machine.arg(1), machine.arg(2))), 0) & 0xFFFFFFFF

    def kind(self, code):
        machine = self.machine
        unit, record = self.unit(code), machine.call(0x6335F0, self.codes[code])
        is_type = lambda row: machine.call(0x629BB0, unit, row) != 0
        stackable = machine.call(0x6289F0, unit) & 0xFF
        machine.w32(unit + 0x60, 0)
        return (ARMOUR * is_type(0x32) | WEAPON * is_type(0x2D) | STACK * bool(stackable) | CHARM * is_type(0xD)
                | PART * (is_type(0x28) and not is_type(7)) | BOOK * (is_type(0x16) or is_type(0x12))
                | PICTURED * bool(machine.call(0x62E8D0, unit) & 0xFF)
                | INVENTORY * bool(machine.read(record + 0x137, 1)[0]))

    def unit(self, code):
        machine = self.machine
        unit, data, path = machine.alloc(0x100), machine.alloc(0x80), machine.alloc(0x40)
        machine.w32(unit, 4)
        machine.w32(unit + 4, self.codes[code])
        machine.w32(unit + 0x14, data)
        machine.w32(unit + 0x2C, path)
        return unit

    def stat_row(self, stat):
        row = self.machine.r32(self.tables + 0xBCC) + stat * 0x144
        return self.machine.read(row + 0x19, 1)[0], self.machine.r32(row + 0x1C), self.machine.r32(row + 0x24)

    def write(self, item):
        machine = self.machine
        unit = self.unit(item["code"])
        data, path = machine.r32(unit + 0x14), machine.r32(unit + 0x2C)
        put8 = lambda offset, value: machine.mu.mem_write(data + offset, bytes((value & 0xFF,)))
        put16 = lambda offset, value: machine.mu.mem_write(data + offset, struct.pack("<H", value & 0xFFFF))
        machine.w32(unit + 0x10, item["location"])
        machine.w32(unit + 0x28, item["uid"])
        machine.w32(unit + 0x60, 1 if item["filled"] else 0)
        self.fillers = item["filled"]
        machine.w32(path + 0xC, item["column"])
        machine.w32(path + 0x10, item["row"])
        machine.w32(data, item["quality"])
        machine.w32(data + 0x18, 0x10 | item["socketed"] << 11 | item["named"] << 24 | item["runeword"] << 26)
        machine.w32(data + 0x1C, item["realm"][0])
        machine.w32(data + 0x20, item["realm"][1])
        machine.w32(data + 0x28, item["id"])
        machine.w32(data + 0x2C, item["ilvl"])
        put16(0x30, item["version"])
        put16(0x32, item["rare"][0])
        put16(0x34, item["rare"][1])
        put16(0x36, item["class_affix"] + self.auto_base if item["class_affix"] else 0)
        for index in range(3):
            prefix, suffix = item["affixes"][2 * index:2 * index + 2]
            put16(0x38 + 2 * index, prefix + self.prefix_base if prefix else 0)
            put16(0x3E + 2 * index, suffix)
        put8(0x44, item["slot"])
        put8(0x45, item["panel"] - 1)
        put8(0x49, item["picture"])
        machine.mu.mem_write(data + 0x4A, item["owner"].encode() + b"\0")
        machine.mu.mem_write(self.runeword + 0x82, struct.pack("<H", item["runeword_id"]))
        self.base = {31: item["defense"], 73: item["max_durability"], 72: item["durability"], 70: item["quantity"], 194: item["sockets"]}
        self.base = {stat: value & 0xFFFFFFFF for stat, value in self.base.items()}
        self.lists = {0: item["props"]}
        if item["quality"] == 5:
            self.lists.update((self.states[index], entries) for index, entries in item["set_props"])
        if item["runeword"]:
            self.lists[0xAB] = item["runeword_props"]
        writer, buffer = machine.alloc(0x14), machine.alloc(0x400)
        machine.call(INIT, writer, buffer, 0x400)
        machine.call(WRITE, unit, writer, 1, 0, limit=2_000_000)
        return machine.read(buffer, machine.call(USED, writer))


def make_list(rng, widths, size):
    """A stat list, by stat and param as game.exe keeps one, its values mostly inside the row's width."""
    entries = {}
    for _ in range(rng.randint(0, size)):
        stat = rng.choice(RUN_STATS if rng.random() < 0.5 else PLAIN_STATS + (326,))
        bits, add, param_bits = widths[stat]
        param = rng.randrange(1 << param_bits) if param_bits else 0
        most = (1 << min(bits, 31)) - 1 - add if bits else 5
        value = rng.choice((0, 1, 1, most, most + 1, -add, -add - 1) if rng.random() < 0.3 else (rng.randint(-add, max(most, -add)),))
        entries[stat, param] = value
    return [(stat, param, value) for (stat, param), value in sorted(entries.items())]


def make_item(rng, kinds, widths, quality):
    kind_code = rng.choice([code for code in CODES if quality == 2 or not kinds[code] & (CHARM | PART | BOOK)] if quality == 2 or rng.random() < 0.8 else CODES)
    kind = kinds[kind_code]
    runeword = quality in (2, 3) and rng.random() < 0.2 and not kind & (CHARM | PART | BOOK)
    affix = lambda: rng.choice((0, rng.randint(1, 600)))
    affixes = [affix() for _ in range(6)]
    if quality == 4 and rng.random() < 0.5:
        affixes[0] = 0
    return {
        "code": kind_code, "location": rng.choice((0, 1, 2, 4)), "slot": rng.randrange(13), "column": rng.randrange(17), "row": rng.randrange(10),
        "panel": rng.randrange(1, 6), "version": rng.choice((0, 1, 100, 101, 1023, 1024)), "uid": rng.getrandbits(32),
        "ilvl": rng.choice((0, -3, 1, 50, 85, 99, 100, 127)), "quality": quality, "picture": rng.randrange(9) if kind & PICTURED else 0,
        "class_affix": rng.choice((0, 0, 1, 44)), "id": rng.choice((0, 1, 5, 7, 8, 300)), "rare": [rng.randrange(1, 260), rng.randrange(1, 260)],
        "affixes": affixes, "filled": rng.choice((0, 0, 1, 6, 9)) if kind & INVENTORY else 0, "socketed": rng.randrange(2),
        "sockets": rng.choice((0, 1, 6, 15, 16)), "runeword": int(runeword), "runeword_id": rng.randrange(0x1000) | 5 << 12,
        "named": int(rng.random() < 0.3), "owner": rng.choice(("Bret", "A_b", "Fifteenletters1")),
        "realm": rng.choice(([0, 0], [0, 0], [7, 0], [rng.getrandbits(32), rng.getrandbits(32) | 1])),
        "defense": rng.choice((-11, -10, 0, 100, 2037, 2038)), "max_durability": rng.choice((0, 30, 255, 256)), "durability": rng.choice((0, 12, 511, 512)),
        "quantity": rng.choice((0, 20, 511, 512)), "props": make_list(rng, widths, 9),
        "set_props": [(index, make_list(rng, widths, 3)) for index in range(5) if rng.random() < 0.4], "runeword_props": make_list(rng, widths, 6),
    }


def braces(values):
    return "{ " + ", ".join(str(value) for value in values) + " }"


def render(item, kind, data):
    fields = [f'"{item["code"]}"', str(kind)]
    fields += [str(item[name]) for name in ("version", "location", "slot", "column", "row", "panel")] + [f"{item['uid']:#x}"]
    fields += [str(item[name]) for name in ("ilvl", "quality", "picture", "class_affix", "id")] + [braces(item["rare"]), braces(item["affixes"])]
    fields += [str(item[name]) for name in ("filled", "socketed", "sockets", "runeword", "runeword_id", "named")] + [f'"{item["owner"]}"']
    fields += [braces(f"{word:#x}" for word in item["realm"])]
    fields += [str(item[name]) for name in ("defense", "max_durability", "durability", "quantity")]
    lists = lambda entries: "{ " + ", ".join(braces(entry) for entry in entries) + " }" if entries else "{}"
    fields += [lists(item["props"]), str(sum(1 << index for index, _ in item["set_props"]))]
    fields += ["{ " + ", ".join(lists(entries) for _, entries in item["set_props"]) + " }" if item["set_props"] else "{}", lists(item["runeword_props"])]
    return "    { " + ", ".join(fields) + f',\n      "{data.hex()}" }},\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("cases", nargs="?", type=int, default=160)
    parser.add_argument("seed", nargs="?", type=int, default=1223)
    parser.add_argument("--out")
    options = parser.parse_args()
    game, rng = Game(), random.Random(options.seed)
    kinds, widths = {code: game.kind(code) for code in CODES}, {stat: game.stat_row(stat) for stat in STATS}
    text = "// Stock game.exe 1.14d, FUN_0062fff0 with is_save 1; tools/emu/item_write.py inc.\n"
    text += "constexpr WrittenStat kWrittenStats[] = {\n" + "".join(f"    {{ {stat}, {bits}, {add}, {param} }},\n" for stat, (bits, add, param) in sorted(widths.items())) + "};\n"
    text += "const WrittenItem kWrittenItems[] = {\n"
    for index in range(options.cases):
        item = make_item(rng, kinds, widths, index % 10)
        text += render(item, kinds[item["code"]], game.write(item))
    text += "};\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as out:
            out.write(text)
        print(f"{options.cases} cases -> {options.out}")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
