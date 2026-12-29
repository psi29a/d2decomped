# SPDX-License-Identifier: GPL-3.0-or-later
"""CubeMain.txt as game.exe 1.14d loads it, against d2d's recipes.

    uv run python load_cube.py                       # tests/load_cube_cases.inc is still game.exe's
    uv run python load_cube.py --mutation-check --d2d lines.txt   # `test_load_cube real > lines.txt`
    uv run python load_cube.py cases                 # write it

FUN_00669130 runs on your own table (from its .bin and its .txt) and on a
made-up one, its inputs through FUN_00669080 -> FUN_00668600 and its
outputs through FUN_006690b0 -> FUN_00668a90. A line per row: enabled,
ladder, min diff, class, op, param, value, numinputs and version, then each
input (+0x14, 8 bytes: flags, item or type, named row, quality, qty) and
each output (+0x4c, 0x54 bytes: flags, kind, item or type, named row,
quality, qty, lvl / plvl / ilvl, prefixes, suffixes, five mods). A blank one
is "-". --mutation-check changes each column of a made-up row in turn: every
one must show.
"""
# gaps-runs: 00669130 00669080 006690b0 00668600 00668a90 006685c0
import struct

import _excel_loader

LOAD_CUBE, LOAD_UNIQUES, LOAD_SETS = 0x669130, 0x6342B0, 0x634DC0
ROWS, COUNT, SIZE = 0x96D628, 0x96D62C, 0x148
CLASSES = ("ama", "sor", "nec", "pal", "bar", "dru", "ass")
MOD = ("mod {}", "mod {} chance", "mod {} param", "mod {} min", "mod {} max")
COLUMNS = ["description", "enabled", "ladder", "min diff", "version", "op", "param", "value", "class", "numinputs", *(f"input {n}" for n in range(1, 8))]
for title, before in (("output", ""), ("output b", "b "), ("output c", "c ")):
    COLUMNS += [title, before + "lvl", before + "plvl", before + "ilvl", *(before + part.format(n) for n in range(1, 6) for part in MOD)]
CODES = ["ac", "str", "dmg%", "dex", "vit", "hp", "mana", "enr", "res-fire", "res-cold"]


def made_mods(before, first):
    return {before + column.format(n): value for n in range(1, 6)
            for column, value in zip(MOD, (CODES[(first + n) % 10], 10 + n, first + 4 * n, first + 4 * n + 1, first + 4 * n + 2))}


# Codes, classes and properties are the game's; what each row holds is made up.
MADE = {
    "CubeMain": _excel_loader.made_table(
        COLUMNS,
        {"description": "made full", "enabled": 1, "ladder": 1, "min diff": 2, "version": 100, "op": 28, "param": 356, "value": 7, "class": "nec", "numinputs": 9,
         "input 1": '"hax,qty=3,mag,nos"', "input 2": '"weap,uni,eth,upg"', "input 3": "any", "input 4": '"cap,sock,noe,bas"', "input 5": "r01",
         "input 6": '"helm,hiq,exc"', "input 7": '"axe,low,eli,nru"',
         "output": '"usetype,crf,reg,pre=11,pre=12,suf=13"', "lvl": 21, "plvl": 22, "ilvl": 23, **made_mods("", 100),
         "output b": '"hax,sock=4,eth,rar"', "b lvl": 31, "b plvl": 32, "b ilvl": 33, **made_mods("b ", 200),
         "output c": '"useitem,mod,uns,rem,rep,rch"', "c lvl": 41, "c plvl": 42, "c ilvl": 43, **made_mods("c ", 300)},
        {"description": "Expansion"},
        {"description": "made names", "enabled": 0, "version": 0, "numinputs": 3, "input 1": "Made Second Unique", "input 2": '"Made First Set Item,qty=2"',
         "input 3": '"r33,qty=12"', "input 4": "Made First Unique", "output": '"Made Second Unique,eth"', "ilvl": 5, "output b": '"Made Second Set Item,eth"', "b ilvl": 6},
        {"description": "made portals", "enabled": 1, "class": "ass", "numinputs": 1, "input 1": '"tors,nor"', "output": "Cow Portal", "output b": "Pandemonium Portal",
         "output c": "Pandemonium Finale Portal"},
        {"description": "made lists", "enabled": 1, "class": "ama", "min diff": 1, "input 1": '"axe,set,tmp"', "input 2": '"zzzz,qty=2"', "input 3": '"hax,what,mag"',
         "output": '"helm,qty=2,low,nor,pre=1,pre=2,pre=3,suf=4,suf=5,suf=6,exc,eli"', "output b": '"cap,what,eth"', "output c": '"weap,uni,set,tmp"',
         "mod 1": "ac", "mod 1 min": -5, "mod 1 max": -1, "mod 2": "str"},
        {"description": "made bare", "class": "zzz"}),
    "UniqueItems": "index|version|enabled|rarity|lvl|code\nMade First Unique|100|1|1|1|cap\nMade Second Unique|100|1|1|17|hax\n",
    "SetItems": "index|set|item|rarity|lvl\nMade First Set Item||cap|1|1\nMade Second Set Item||hax|1|18\n",
    # What d2d looks the codes up in; game.exe keeps your own tables.
    "ItemTypes": "ItemType|Code\nMade Weapon|weap\nMade Axe|axe\nMade Helm|helm\nMade Torso|tors\nMade Rune|rune\n",
    "Weapons": "name|type|code\nMade Hand Axe|axe|hax\n",
    "Armor": "name|type|code\nMade Cap|helm|cap\n",
    "Misc": "name|type|code\nMade Rune|rune|r01\nMade Last Rune|rune|r33\n",
}


def dump(loaders, tables):
    e = loaders.e
    if tables:
        for address in (LOAD_UNIQUES, LOAD_SETS, LOAD_CUBE):
            loaders.load(address, tables)

    def shown_input(record):
        flags, what, named, quality, qty = struct.unpack("<3H2B", e.read(record, 8))
        if not any((flags, what, named, quality, qty)):
            return "-"
        code = "any" if what == 0xFFFF else loaders.types[what] if flags & 2 else loaders.item_codes[what]
        return f"{flags:x}/{code}/{named}/{quality}/{qty}"

    def shown_output(record):
        fields = e.read(record, 0x54)
        flags, what, named, quality, qty, kind, lvl, plvl, ilvl = struct.unpack_from("<3H6B", fields)
        affixes = struct.unpack_from("<6H", fields, 0xC)
        mods = [struct.unpack_from("<iHhhBx", fields, 0x18 + 12 * at) for at in range(5)]
        if not any(fields[:0x18]) and all(mod[0] < 0 for mod in mods):
            return "-"
        code = loaders.item_codes[what] if kind == 0xFC else loaders.types[what] if kind == 0xFD else "-"
        listed = " ".join("-" if code < 0 else f"{loaders.properties[code]}/{param}/{low}/{high}/{chance}" for code, param, low, high, chance in mods)
        return f"{flags:x}/{kind:x}/{code}/{named}/{quality}/{qty} lvl {lvl} {plvl} {ilvl} pre {affixes[0]} {affixes[1]} {affixes[2]} suf {affixes[3]} {affixes[4]} {affixes[5]} mods {listed}"

    lines = []
    for row in range(e.r32(COUNT)):
        record = e.r32(ROWS) + row * SIZE
        enabled, ladder, least, cls, op = e.read(record, 5)
        param, value = struct.unpack("<2i", e.read(record + 8, 8))
        lines.append(f"{row} enabled {enabled} ladder {ladder} diff {least} class {'-' if cls == 0xFF else CLASSES[cls]} op {op} {param} {value}"
                     f" inputs {e.read(record + 0x10, 1)[0]} version {loaders.u16(record + 0x12)}: {' '.join(shown_input(record + 0x14 + 8 * at) for at in range(7))}"
                     + "".join(f" | {shown_output(record + 0x4C + 0x54 * at)}" for at in range(3)))
    return lines


def mutations(loaders):
    """Every column of the full row changed in turn."""
    other = {column: "red-dmg" for column in COLUMNS if column.removeprefix("b ").removeprefix("c ") in [f"mod {n}" for n in range(1, 6)]}
    other |= {"class": "dru", **{column: "cap" for column in COLUMNS if column.startswith(("input", "output"))}}
    for title, tables in _excel_loader.changed_cells(MADE, "CubeMain", 1, COLUMNS[1:], other):
        yield title, dump(loaders, tables)


if __name__ == "__main__":
    _excel_loader.main(__doc__, "load_cube.py", "load_cube_cases.inc", MADE, dump, mutations)
