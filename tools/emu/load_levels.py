# SPDX-License-Identifier: GPL-3.0-or-later
"""Levels.txt as game.exe 1.14d loads it, against d2d's levels.

    uv run python load_levels.py                       # tests/load_levels_cases.inc is still game.exe's
    uv run python load_levels.py --mutation-check --d2d lines.txt   # `test_load_levels real > lines.txt`
    uv run python load_levels.py cases                 # write it

FUN_0061c540 runs on your own table (from its .bin and its .txt), and on it
again with made-up cells in three of its rows; only those cells are printed.
Two lines per level, after its Id. "names": act, the LevelName and LevelWarp
keys, the waypoint (255: none, its act isn't printed). "world": the monster columns (MonDen, MonUMin, MonUMax,
MonWndr, MonSpcWalk, rangedspawn, NumMon), the MonStats rows of mon, nmon
and umon up to the counts the loader takes (+0x33..+0x35), MonLvl1Ex..3Ex
and MonLvl1, ObjGrp and ObjPrb, cmon / cpct, then Pal, Rain, Mud,
FloorFilter, Teleport and what SoundEnv's row of SoundEnviron.txt holds
(looked up here, not by game.exe). --d2d also compares the texts of the
LevelName keys (+0x16e), which are your game's language.
Not compared: camt1..4 (the list puts all four at +0xdc), and what d2d
doesn't read of the list: NoPer, IsInside, DrawEdges, BlankScreen, Quest,
MonLvl2, MonLvl3. EntryFile, Themes and WarpDist, which d2d reads as they
are where it uses them, aren't either.
--mutation-check changes each column of a made-up row in turn: every one
must show.
"""
# gaps-runs: 0061c540
import struct

import _excel_loader

LOAD_LEVELS, ROWS, COUNT, SIZE = 0x61C540, 0x96C888, 0x96C88C, 0x220
SOUNDS = ("Song", "Material 1", "Day Ambience", "Night Ambience", "Day Event", "Night Event", "Event Delay")
DIFFICULTIES = ("", "(N)", "(H)")
COLUMNS = ["Id", "Act", "LevelName", "LevelWarp", "Waypoint", "Pal", "Rain", "Mud", "FloorFilter", "Teleport", "SoundEnv",
           *("MonDen" + tail for tail in DIFFICULTIES), *("MonUMin" + tail for tail in DIFFICULTIES), *("MonUMax" + tail for tail in DIFFICULTIES),
           "MonWndr", "MonSpcWalk", "rangedspawn", "NumMon", "MonLvl1", "MonLvl1Ex", "MonLvl2Ex", "MonLvl3Ex",
           *(f"{prefix}{at}" for prefix in ("mon", "nmon", "umon") for at in range(1, 26)),
           *(f"ObjGrp{at}" for at in range(8)), *(f"ObjPrb{at}" for at in range(8)),
           *(f"cmon{at}" for at in range(1, 5)), *(f"cpct{at}" for at in range(1, 5))]
MONSTERS = ["zombie1", "fallen1", "skeleton1", "brute1", "goatman1", "fallenshaman1", "wraith1", "corruptrogue1", "bighead1", "arach1"]


def monsters(prefix, count, first):
    return {f"{prefix}{at}": MONSTERS[(first + at) % len(MONSTERS)] for at in range(1, count + 1)}


# The Ids are three cave levels'; monster Ids are the game's, all else is made up.
MADE = {
    "Levels": _excel_loader.made_table(
        COLUMNS,
        {"Id": 8, "Act": 2, "LevelName": "Made Cave", "LevelWarp": "To The Made Cave", "Waypoint": 5, "Pal": 3, "Rain": 1, "Mud": 1, "FloorFilter": 1,
         "Teleport": 2, "SoundEnv": 201, "MonDen": 1111, "MonDen(N)": 2222, "MonDen(H)": 70000, "MonUMin": 1, "MonUMin(N)": 2, "MonUMin(H)": 3,
         "MonUMax": 4, "MonUMax(N)": 5, "MonUMax(H)": 255, "MonWndr": 1, "MonSpcWalk": 40, "rangedspawn": 1, "NumMon": 13, "MonLvl1": 21,
         "MonLvl1Ex": 22, "MonLvl2Ex": 43, "MonLvl3Ex": 84, **monsters("mon", 25, 0), **monsters("nmon", 25, 3), **monsters("umon", 25, 6),
         **{f"ObjGrp{at}": 10 + at for at in range(8)}, **{f"ObjPrb{at}": 20 + 3 * at for at in range(8)},
         **monsters("cmon", 4, 1), **{f"cpct{at}": 11 * at for at in range(1, 5)}},
        {"Id": 9, "LevelName": "Made Bare", "Waypoint": 255, "Teleport": 0, "SoundEnv": 201},
        {"Id": 10, "Act": 4, "LevelName": "Made Few", "LevelWarp": "To The Made Few", "Waypoint": 0, "Pal": 1, "Teleport": 1, "SoundEnv": 202, "MonDen": -1,
         "NumMon": 3, **monsters("mon", 2, 4), **monsters("nmon", 1, 5), "cmon2": "fallen1", "cpct2": 100, "cpct3": 7}),
    "SoundEnviron": "|".join(("Index", *SOUNDS)) + "\n" + "\n".join("|".join(str(first + at) for at in range(8)) for first in (201, 202)) + "\n",
    # Only for d2d without the game data, whose loader wants both; game.exe and the merged run keep your own.
    "ItemTypes": "ItemType|Code\nMade Axe|axe\n",
    "Weapons": "name|type|code\nMade Hand Axe|axe|hax\n",
}
MADE["SoundEnviron"] = MADE["SoundEnviron"].replace("\n202|203|", "\n202|303|")


def cells(data):
    return [row.split("\t") for row in data.decode("latin-1").split("\r\n") if row]


def merged(real, text):
    """The real table with the made-up cells in the rows of the made-up Ids; a column it lacks added."""
    rows, made = cells(real), cells(_excel_loader.table_bytes(text))
    header = rows[0]
    added = [title for title in made[0] if title not in header]
    where = [(header + added).index(title) for title in made[0]]
    by_id = {row[0]: row for row in made[1:]}
    out = [header + added]
    for row in rows[1:]:
        row = row + [""] * (len(header) + len(added) - len(row))
        for at, cell in zip(where, by_id.get(row[header.index("Id")], ())):
            row[at] = cell
        out.append(row)
    return "".join("\t".join(row) + "\r\n" for row in out).encode("latin-1")


def records(loaders):
    e = loaders.e
    rows, count = e.r32(ROWS), e.r32(COUNT)
    found = [e.read(rows + at * SIZE, SIZE) for at in range(count)]
    assert [struct.unpack_from("<H", record)[0] for record in found] == list(range(count))
    return found[1:]                                    # Id 0 is no level


def string(record, at, room):
    return record[at:at + room].split(b"\0")[0].decode("latin-1")


def dump(loaders, tables):
    made = set()
    if tables:
        loaders.load(LOAD_LEVELS, {"Levels": merged(loaders.text("Levels"), tables["Levels"])}, 0)
        made = {int(row[0]) for row in cells(_excel_loader.table_bytes(tables["Levels"]))[1:]}
    sounds = cells(_excel_loader.table_bytes(tables["SoundEnviron"]) if tables else loaders.text("SoundEnviron"))
    where = [sounds[0].index(title) for title in SOUNDS]
    names, world = [], []
    for record in records(loaders):
        def of(form, at, record=record):
            return struct.unpack_from("<" + form, record, at)
        level = of("H", 0)[0]
        if made and level not in made:
            continue
        act = "-" if record[0xE4] == 255 else record[3]
        names.append(f"names {level} act {act} '{string(record, 0xF5, 40)}' '{string(record, 0x11D, 40)}' waypoint {record[0xE4]}")
        lists = " ".join(f"{name}: " + " ".join(map(str, of(f"{record[count]}h", at))) for name, at, count in
                         (("mon", 0x36, 0x33), ("nmon", 0x68, 0x34), ("umon", 0x9A, 0x35)))
        mlvl = [*of("3H", 0x16), *of("H", 0x10)]
        critters = " ".join("-" if row < 0 else f"{row}/{percent}" for row, percent in zip(of("4h", 0xCC), of("4H", 0xD4)))
        heard = next(([int(row[at] or 0) for at in where] for row in sounds[1:] if row[sounds[0].index("Index")] == str(record[0x21C])), [0] * 7)
        world.append(f"world {level} den {of('3i', 0x1C)} umin {of('3B', 0x28)} umax {of('3B', 0x2B)} wander {record[0x2E]} walk {record[0x2F]}"
                     f" ranged {record[0x31]} num {record[0x32]} {lists} mlvl {mlvl} obj {list(record[0xE5:0xF5])} critters {critters}"
                     f" pal {record[2]} rain {record[5]} mud {record[6]} filter {of('I', 0x214)[0]} teleport {record[4]} sounds {heard}"
                     .replace(",", "").replace("(", "").replace(")", "").replace("[", "").replace("]", ""))
    return names + world


def texts(loaders):
    """The LevelName texts the load keeps (+0x16e, 40 wide characters)."""
    dump(loaders, {**MADE, "Levels": "Id\n"})           # your own rows again
    return [f"text {struct.unpack_from('<H', record)[0]} {record[0x16E:0x1BE].decode('utf-16-le').split(chr(0))[0]}" for record in records(loaders)]


def mutations(loaders):
    other = {f"{prefix}{at}": "wraith2" for prefix in ("mon", "nmon", "umon", "cmon") for at in range(1, 26)}
    other |= {"LevelName": "Made Other", "LevelWarp": "To The Other", "SoundEnv": "202"}
    columns = [title for title in COLUMNS if title != "Id"]
    for title, tables in _excel_loader.changed_cells(MADE, "Levels", 1, columns=columns, other=other):
        yield title, dump(loaders, tables)


if __name__ == "__main__":
    _excel_loader.main(__doc__, "load_levels.py", "load_levels_cases.inc", MADE, dump, mutations, texts)
