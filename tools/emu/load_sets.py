# SPDX-License-Identifier: GPL-3.0-or-later
"""Sets.txt and SetItems.txt as game.exe 1.14d loads them, against d2d's sets.

    uv run python load_sets.py                       # tests/load_sets_cases.inc is still game.exe's
    uv run python load_sets.py --mutation-check --d2d lines.txt   # `test_load_sets real > lines.txt`
    uv run python load_sets.py cases                 # write it

FUN_00634dc0 runs on your own two tables (from their .bin and their .txt)
and on made-up ones.

* A line per Sets row (0x128 bytes): its name's key, version (+4), how many
  items it has (+0xc, counted by the loader), the 8 partial bonuses (+0x10)
  and the 8 full ones (+0x90).
* A line per SetItems row (0x1b8): index, item (+0x28), set (+0x2c), its
  place in the set (+0x2e, row order), the set's version (+0x22), lvl,
  lvl req, rarity, cost mult / add, the two colours (+0x40, +0x41), the
  sounds (+0x82, +0x84) and dropsfxframe (+0x86), add func (+0x87), its
  9 mods (+0x88) and its 10 bonuses (+0x118).
* The loader's own fields, checked here: +0 the row, +0x24 the string id of
  index (0x1507 for a key no table has), the set's item pointers (+0x110).

Not compared: flippyfile (+0x42), which d2d doesn't read, and invfile (+0x62),
which apps/d2d/load.cpp takes as it stands. A `state` mod's param is its States
row (FUN_006336a0; six sets' full bonuses: fullsetgeneric 175, monsterset 176). --mutation-check changes each other
column of a made-up row of both tables in turn: every one must show.
"""
# gaps-runs: 00634dc0 006336a0 006117b0
import struct

import _excel_loader

LOAD_SETS, LOAD_SOUND_NAMES = 0x634DC0, 0x659BB0
SETS, SET_COUNT, SET_SIZE = 0x96C83C, 0x96C840, 0x128
ITEMS, ITEM_COUNT, ITEM_SIZE = 0x96C848, 0x96C84C, 0x1B8
PARTIAL = [f"{n}{side}" for n in range(2, 6) for side in "ab"]
BONUS = [f"{n}{side}" for n in range(1, 6) for side in "ab"]
SET_COLUMNS = ["index", "name", "version", *(f"P{field}{at}" for at in PARTIAL for field in ("Code", "Param", "Min", "Max")),
               *(f"F{field}{at}" for at in range(1, 9) for field in ("Code", "Param", "Min", "Max"))]
ITEM_COLUMNS = ["index", "set", "item", "rarity", "lvl", "lvl req", "chrtransform", "invtransform", "invfile", "flippyfile", "dropsound", "dropsfxframe",
                "usesound", "cost mult", "cost add", "add func", *(f"{field}{at}" for at in range(1, 10) for field in ("prop", "par", "min", "max")),
                *(f"a{field}{at}" for at in BONUS for field in ("prop", "par", "min", "max"))]
CODES = ["ac", "str", "dmg%", "dex", "vit", "hp", "mana", "enr", "res-fire", "res-cold"]


def filled(columns, places, first):
    """Made-up mods for every place: {column: cell}."""
    return {column.format(at): value for index, at in enumerate(places)
            for column, value in zip(columns, (CODES[index % 10], first + 4 * index, first + 4 * index + 1, first + 4 * index + 2))}


def item(index, in_set, code, number, **more):
    return {"index": index, "set": in_set, "item": code, "rarity": number, "lvl": number + 1, "lvl req": number + 2, "cost mult": number + 3,
            "cost add": number + 4, **more}


# Codes, properties, colours, sounds and the names' keys are the game's; what each row holds is made up.
MADE = {
    "Sets": _excel_loader.made_table(
        SET_COLUMNS,
        {"index": "Made Set One", "name": "Runeword1", "version": 0, **filled(("PCode{}", "PParam{}", "PMin{}", "PMax{}"), PARTIAL, 100),
         **filled(("FCode{}", "FParam{}", "FMin{}", "FMax{}"), range(1, 9), 200)},
        {"index": "Made Set Two", "name": "Runeword2", "version": 100, "PCode2a": "att-skill", "PParam2a": "Teeth", "PMin2a": -5, "PMax2a": 70000,
         "FCode1": "aura", "FParam1": "Fanaticism", "FMin1": 1, "FMax1": 2, "FCode3": "ac",
         "FCode4": "state", "FParam4": "Freeze", "FMin4": 1, "FMax4": 1},
        {"index": "Expansion"},
        {"index": "Made Set None", "name": "Runeword3", "version": 100}),
    "SetItems": _excel_loader.made_table(
        ITEM_COLUMNS,
        item("Made Full", "Made Set Two", "hax", 11, chrtransform="cred", invtransform="cblu", invfile="invmade", flippyfile="flpmade", dropsound="item_amulet",
             dropsfxframe=13, usesound="item_belt", **{"add func": 2}, **filled(("prop{}", "par{}", "min{}", "max{}"), range(1, 10), 300),
             **filled(("aprop{}", "apar{}", "amin{}", "amax{}"), BONUS, 400)),
        item("Made First", "Made Set One", "cap", 21),
        item("Made Second", "Made Set Two", "cap", 31, prop1="skill", par1="Teeth", min1=-2, max1=-1, prop2="ac", aprop2a="str", amin2a=3, amax2a=3, **{"add func": 1}),
        {"index": "Expansion"},
        item("Made Third", "Made Set Two", "axe", 0),
        item("Made Alone", "", "cap", 41),
        item("Made Fourth", "Made Set One", "cap", 4464, chrtransform="whit")),
    # What d2d looks the names up in; game.exe keeps your own tables.
    "ItemTypes": "ItemType|Code\nMade Axe|axe\n",
    "Weapons": "name|type|code\nMade Hand Axe|axe|hax\n",
    "Skills": "skill|Id\nTeeth|67\nFanaticism|122\n",
    "States": "state|id\nnone|0\nfreeze|1\n",
}


def dump(loaders, tables):
    e = loaders.e
    if tables:
        if not getattr(loaders, "sound_names", False):  # the whole load frees them at its end (FUN_00659c30)
            loaders.load(LOAD_SOUND_NAMES, {})
            loaders.sound_names = True
        loaders.load(LOAD_SETS, tables)
    cells = {}
    for name in ("Sets", "SetItems"):
        text = _excel_loader.table_bytes(tables[name]) if tables else loaders.text(name)
        head, *rows = [row.split("\t") for row in text.decode("latin-1").split("\r\n") if row]
        cells[name] = [dict(zip(head, row)) for row in rows if row[0] not in ("", "Expansion")]
    assert (len(cells["Sets"]), len(cells["SetItems"])) == (e.r32(SET_COUNT), e.r32(ITEM_COUNT))
    lines, members = [], {}
    for row in range(len(cells["SetItems"])):
        record = e.r32(ITEMS) + row * ITEM_SIZE
        in_set, place = loaders.s16(record + 0x2C), loaders.s16(record + 0x2E)
        index, version = e.cstr(record + 2), 0
        assert loaders.u16(record) == row
        assert loaders.u16(record + 0x24) == (loaders.string_id(index) or 0x1507)
        if in_set >= 0:
            owner = e.r32(SETS) + in_set * SET_SIZE
            assert place == members.setdefault(in_set, 0) and e.r32(owner + 0x110 + 4 * place) == record
            members[in_set] += 1
            version = loaders.s16(record + 0x22)
        else:
            assert (place, loaders.u16(record + 0x22)) == (0, 0)
            place = -1
        level, required = struct.unpack("<HH", e.read(record + 0x30, 4))
        rarity, mul, add = struct.unpack("<3i", e.read(record + 0x34, 12))
        colours = [loaders.colours.get(colour, "-") for colour in e.read(record + 0x40, 2)]
        drop, use = (loaders.sounds.get(loaders.u16(record + at), "-") if loaders.u16(record + at) else "-" for at in (0x82, 0x84))
        frame, add_func = e.read(record + 0x86, 2)
        lines.append(f"{index} item {e.read(record + 0x28, 4).decode('latin-1').rstrip()} set {in_set} place {place} version {version} lvl {level} req {required}"
                     f" rarity {rarity} cost {mul} {add} colours {colours[0]} {colours[1]} sounds {drop} {use} {frame} add {add_func}"
                     f" mods {loaders.mods(record + 0x88, 9)} bonus {loaders.mods(record + 0x118, 10)}")
    for row, cell in enumerate(cells["Sets"]):
        record = e.r32(SETS) + row * SET_SIZE
        assert loaders.u16(record) == row and loaders.u16(record + 2) == loaders.string_id(cell["name"]) != 0
        pieces = e.r32(record + 0xC)
        assert pieces == members.get(row, 0)
        lines.append(f"{cell['name']} version {loaders.u16(record + 4)} pieces {pieces} partial {loaders.mods(record + 0x10, 8)} full {loaders.mods(record + 0x90, 8)}")
    return lines


def mutations(loaders):
    """Every column d2d reads of a full row of each table changed in turn."""
    other = {column: "red-dmg" for column in SET_COLUMNS + ITEM_COLUMNS if column.startswith(("PCode", "FCode", "prop", "aprop"))}
    for title, tables in _excel_loader.changed_cells(MADE, "Sets", 1, other={**other, "index": "Made Changed", "name": "Runeword4"}):
        yield f"Sets {title}", dump(loaders, tables)
    other |= {"index": "Made Changed", "set": "Made Set One", "item": "cap", "chrtransform": "whit", "invtransform": "whit", "dropsound": "item_bow", "usesound": "item_bow"}
    for title, tables in _excel_loader.changed_cells(MADE, "SetItems", 1, [column for column in ITEM_COLUMNS if column not in ("flippyfile", "invfile")], other):
        yield f"SetItems {title}", dump(loaders, tables)


if __name__ == "__main__":
    _excel_loader.main(__doc__, "load_sets.py", "load_sets_cases.inc", MADE, dump, mutations)
