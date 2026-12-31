# SPDX-License-Identifier: GPL-3.0-or-later
"""Runes.txt as game.exe 1.14d loads it, against d2d's runewords.

    uv run python load_runes.py                       # tests/load_runes_cases.inc is still game.exe's
    uv run python load_runes.py --mutation-check --d2d lines.txt   # `test_load_runes real > lines.txt`
    uv run python load_runes.py cases                 # write it

FUN_006394a0 runs on your own table (from its .bin and its .txt) and on a
made-up one. A line per row: Name, complete (+0x80), server (+0x81), the low
12 bits of Name's string id (+0x82, FUN_00524d30), the item types it takes
(+0x86) and refuses (+0x92), its runes (+0x98) and its seven mods (+0xb0:
property, param through FUN_006336a0, min, max). "Rune Name" (+0x40), which
d2d doesn't read, isn't compared. --mutation-check changes
each other column of the made-up table in turn: every one must show.
"""
# gaps-runs: 006394a0 006336a0
import struct

import _excel_loader

LOAD_RUNES = 0x6394A0
ROWS, COUNT, SIZE = 0x96CA9C, 0x96CA98, 0x120
COLUMNS = ["Name", "Rune Name", "complete", "server", *(f"itype{n}" for n in range(1, 7)), *(f"etype{n}" for n in range(1, 4)),
           *(f"Rune{n}" for n in range(1, 7)), *(f"T1{field}{n}" for n in range(1, 8) for field in ("Code", "Param", "Min", "Max"))]


def mods(*found):
    return {f"T1{field}{at}": value for at, mod in enumerate(found, 1) for field, value in zip(("Code", "Param", "Min", "Max"), mod)}


# The names, codes and properties are the game's keys; what each row holds is made up.
MADE = {
    "Runes": _excel_loader.made_table(
        COLUMNS,
        {"Name": "Runeword1", "Rune Name": "Made Full", "complete": 1, "server": 1, "itype1": "axe", "itype2": "helm", "itype3": "shie",
         "itype4": "rune", "itype5": "tors", "itype6": "weap", "etype1": "bow", "etype2": "staf", "etype3": "orb",
         "Rune1": "r01", "Rune2": "r02", "Rune3": "r03", "Rune4": "r04", "Rune5": "r05", "Rune6": "r33",
         **mods(("ac", 1, 2, 3), ("str", 4, 5, 6), ("dmg%", 7, 8, 9), ("dex", 10, 11, 12), ("vit", 13, 14, 15), ("hp", 16, 17, 18), ("mana", 19, 20, 21))},
        {"Name": "Runeword2", "complete": 0, "itype1": "weap", "Rune1": "r10"},
        {"Name": "Expansion"},
        {"Name": "Runeword3", "complete": 1, "itype1": "tors", "etype1": "axe", "Rune1": "r01", "Rune2": "r01",
         **mods(("aura", "Fanaticism", -7, 70000), ("AC%", "-3", -20, -10), ("att-skill", "Teeth", 5, 6), ("str", "", "", ""))},
        {"Name": "Runeword22", "complete": 1, "server": 1, "itype1": "helm", "Rune1": "r32", **mods(("ac", 0, 0, 0), ("ac", 0, 9, 1))},
    ),
    # What d2d looks the names up in; game.exe keeps your own tables.
    "ItemTypes": "ItemType|Code\nMade Axe|axe\n",
    "Weapons": "name|type|code\nMade Hand Axe|axe|hax\n",
    "Skills": "skill|Id\nTeeth|67\nFanaticism|122\n",
}


def dump(loaders, tables):
    e = loaders.e
    if tables:
        loaders.load(LOAD_RUNES, tables)
    lines = []

    def listed(codes):
        """The filled places, which come first."""
        filled = [code for code in codes if code]
        assert codes[:len(filled)] == filled, f"a gap in {codes}"
        return ",".join(filled) or "-"

    for row in range(e.r32(COUNT)):
        record = e.r32(ROWS) + row * SIZE
        includes = [loaders.types[item_type] for item_type in struct.unpack("<6H", e.read(record + 0x86, 12))]
        excludes = [loaders.types[item_type] for item_type in struct.unpack("<3H", e.read(record + 0x92, 6))]
        runes = ["" if rune < 0 else loaders.item_codes[rune] for rune in struct.unpack("<6i", e.read(record + 0x98, 24))]
        lines.append(f"{e.cstr(record)} complete {e.read(record + 0x80, 1)[0]} server {e.read(record + 0x81, 1)[0]} id {loaders.u16(record + 0x82) & 0xFFF}"
                     f" types {listed(includes)} not {listed(excludes)} runes {listed(runes)} mods {loaders.mods(record + 0xB0, 7)}")
    return lines


def mutations(loaders):
    """Every column of the full row changed in turn."""
    other = {"Name": "Runeword4", **{column: "swor" if "type" in column else "r20" for column in COLUMNS if column.startswith(("itype", "etype", "Rune")) and " " not in column},
             **{f"T1Code{n}": "enr" for n in range(1, 8)}}
    for title, tables in _excel_loader.changed_cells(MADE, "Runes", 1, [column for column in COLUMNS if column != "Rune Name"], other):
        yield title, dump(loaders, tables)


if __name__ == "__main__":
    _excel_loader.main(__doc__, "load_runes.py", "load_runes_cases.inc", MADE, dump, mutations)
