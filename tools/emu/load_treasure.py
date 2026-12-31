# SPDX-License-Identifier: GPL-3.0-or-later
"""TreasureClassEx.txt as game.exe 1.14d loads it, against d2d's classes.

    uv run python load_treasure.py                       # tests/load_treasure_cases.inc is still game.exe's
    uv run python load_treasure.py --mutation-check --d2d lines.txt   # `test_load_treasure real > lines.txt`
    uv run python load_treasure.py cases                 # write it

FUN_0065a390 runs whole on your own table (from its .bin and its .txt) and
on a made-up one: the auto classes (FUN_006541c0), then FUN_006547d0, each
entry through FUN_00654440. A line per TreasureClassEx row, up to the first
empty name: group (0, or the row's plus the auto classes' groups), level,
picks (0 is 1), NoDrop, the four quality modifiers, the next row's name
while it has the same nonzero group, and the entries: item code or class
name, weight, flags (1 unique, 2 set, 4 class), the unique / set row or the
gold's mul. --mutation-check changes each column of the made-up table in
turn: every one must show.
"""
# gaps-runs: 0065a390 006547d0 00654440
import _excel_loader

LOAD_TREASURE, LOAD_UNIQUES, LOAD_SETS = 0x65A390, 0x6342B0, 0x634DC0
CLASSES, COUNT, LINK, AUTO_GROUPS = 0x96C5EC, 0x96C5F0, 0x96C5E8, 0x96D4B0
FIRST_ROW, SIZE, ENTRY = 161, 0x2C, 0x1C
HEAD = "Treasure Class|group|level|Picks|Unique|Set|Rare|Magic|NoDrop|" + "|".join(f"Item{n}|Prob{n}" for n in range(1, 11))


def made_row(name, numbers, *entries):
    cells = [name, *map(str, numbers)]
    for item, prob in entries:
        cells += [item, str(prob)]
    return "|".join(cells + [""] * (HEAD.count("|") + 1 - len(cells)))


# Item codes and classes are the game's names; every number is made up.
MADE = {
    "TreasureClassEx": "\n".join([
        HEAD,
        made_row("Made Plain", (0, 0, 1, 0, 0, 0, 0, 100), ("hax", 7), ("r01", 3)),
        made_row("Made Gold", ("", "", "", "", "", "", "", ""), ("gld", 5), ('"gld,mul=1280"', 6), ('"gld,mul=33"', 2)),
        made_row("Made Group A", (3, 5, 2, 800, 700, 600, 500, 19), ("Made Plain", 4), ("hax", 1)),
        made_row("Made Group B", (3, 9, -4, 1, 2, 3, 4, 0), ("Made Group A", 1), ("Made Gold", 1), ("Made Plain", 2)),
        made_row("Made Group C", (3, 2, 0, 1024, 0, 0, 1, 1), ("r01", 60000)),
        made_row("Made Other Group", (4, 90, 7, 0, 0, 0, 0, 0), ("Made Group C", 2)),
        made_row("Made Weights", (0, 0, 1, 0, 0, 0, 0, 1), ("hax", 0), ("r01", ""), ("hax", 1), ("Made Plain", 0), ("r01", 2), ("cap", -3), ("cap", 9)),
        made_row("Made Full", (0, 1, 6, 9, 8, 7, 6, 5), *(((("hax", "r01", "cap", "gld", "Made Plain") * 2)[at], at + 1) for at in range(10))),
        made_row("Made Named", (0, 0, 1, 0, 0, 0, 0, 0), ("Made Second Unique", 3), ("Made First Set Item", 4), ("Made Second Set Item", 5), ("hax", 6)),
        made_row("Made Empty", (0, 0, 1, 0, 0, 0, 0, 12)),
        made_row("Expansion", ("",) * 8),
        made_row("Made Last", (4, 95, 1, 0, 0, 0, 0, 8), ("Made Named", 1)),
    ]) + "\n",
    "UniqueItems": "index|version|enabled|rarity|lvl|code\nMade First Unique|100|1|1|1|cap\nMade Second Unique|100|1|1|1|hax\n",
    "SetItems": "index|set|item|rarity|lvl\nMade First Set Item||cap|1|1\nMade Second Set Item||hax|1|1\n",
    # What d2d looks the codes up in; game.exe keeps your own tables.
    "ItemTypes": "ItemType|Code\nMade Axe|axe\nMade Helm|helm\nMade Rune|rune\nMade Gold|gold\n",
    "Weapons": "name|type|code\nMade Hand Axe|axe|hax\n",
    "Armor": "name|type|code\nMade Cap|helm|cap\n",
    "Misc": "name|type|code\nMade Rune|rune|r01\nMade Gold|gold|gld\n",
}


def dump(loaders, tables):
    e = loaders.e
    if tables:
        for slot in (CLASSES, COUNT, AUTO_GROUPS):      # as at the program's start: the loader adds to them
            e.w32(slot, 0)
        for address in (LOAD_UNIQUES, LOAD_SETS, LOAD_TREASURE):
            loaders.load(address, tables, 0)
    names, classes, autos = loaders.names(LINK), e.r32(CLASSES), e.r32(AUTO_GROUPS)
    text = _excel_loader.table_bytes(tables["TreasureClassEx"]) if tables else loaders.text("TreasureClassEx")
    rows = [row.split("\t")[0] for row in text.decode("latin-1").split("\r\n")[1:]]
    for index, name in enumerate((name for name in rows if name not in ("", "Expansion")), FIRST_ROW):
        assert names[index] == name.lower()             # the link keeps lower case
        names[index] = name
    lines = []
    count = e.r32(COUNT)
    for index in range(FIRST_ROW, count):
        record = classes + index * SIZE
        group, level = loaders.s16(record), loaders.s16(record + 2)
        magic, rare, sets, unique, *flag_mods = (loaders.s16(record + 0x1A + 2 * at) for at in range(6))
        assert flag_mods == [0, 0]                      # +0x22 / +0x24: no column writes them
        follows = index + 1 < count and group and loaders.s16(record + SIZE) == group
        line = (f"{names[index]} group {group - autos if group else 0} level {level} picks {e.s32(record + 0x10)} nodrop {e.s32(record + 0x14)}"
                f" mods {unique} {sets} {rare} {magic} next {names[index + 1] if follows else '-'}:")
        entries, total = e.r32(record + 4), e.r32(record + 0xC)
        starts = [e.r32(e.r32(record + 0x28) + at * ENTRY + 4) for at in range(entries)] + [total]
        for at in range(entries):
            entry = e.r32(record + 0x28) + at * ENTRY
            flags, item = e.read(entry + 0xC, 1)[0] & 7, loaders.u16(entry + 8)
            assert not any(e.read(entry + 0xE, 0xC))    # cu= .. cg=: no row has them
            name = names[item] if flags & 4 else loaders.item_codes[item]
            line += f" {name}*{starts[at + 1] - starts[at]}/{flags}/{loaders.u16(entry + 0xA)}"
        lines.append(line)
    return lines


def mutations(loaders):
    """Every column of the row that fills them all changed in turn."""
    row = next(at for at, line in enumerate(MADE["TreasureClassEx"].splitlines()) if line.startswith("Made Full"))
    other = {"Treasure Class": "Made Changed", **{f"Item{at}": "cap" if at % 5 != 3 else "hax" for at in range(1, 11)}}
    for title, tables in _excel_loader.changed_cells(MADE, "TreasureClassEx", row, other=other):
        yield title, dump(loaders, tables)


if __name__ == "__main__":
    _excel_loader.main(__doc__, "load_treasure.py", "load_treasure_cases.inc", MADE, dump, mutations)
