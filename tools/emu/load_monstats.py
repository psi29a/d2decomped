# SPDX-License-Identifier: GPL-3.0-or-later
"""MonStats.txt as game.exe 1.14d loads it, against d2d's monster types.

    uv run python load_monstats.py                       # tests/load_monstats_cases.inc is still game.exe's
    uv run python load_monstats.py --mutation-check --d2d lines.txt   # `test_load_monstats real > lines.txt`
    uv run python load_monstats.py cases                 # write it

FUN_00651210 runs on your own table (from its .bin and its .txt), and on it
again with made-up cells in three of its rows; only those rows are printed.
Four lines per row and one per difficulty: "names" (the rows and names its links hold, the string ids of NameStr and
DescStr), "flags" (+0xc, the ones d2d reads), "numbers", "skills", then "easy", "nightmare" and "hell". The El types d2d
has no kind for print as "other", and frze as cold, as d2d's el_type has them. The modes' animation
bases (+0x36, +0x38) come from FUN_00650f00, which the loader ends on.
Not compared: the columns d2d doesn't read (SetBoss, BossXfer, petIgnore, genericSpawn, placespawn without a spawn,
inventory, enabled, MissS2..S4, MissSQ, SkillDamage, SendSkills and the Spl ones), the Id (its record has none), a
cell past its field's width (game.exe keeps the low byte or word, d2d the number), and MonStats2's columns,
which another loader reads. TransLvl is compared, the row's place in its class (+0x4b) isn't: d2d has none.
--mutation-check changes each column of a made-up row in turn: every one
must show.
"""
# gaps-runs: 00651210
import struct

import _excel_loader
from load_levels import cells, merged

LOAD_MONSTATS, ROWS, COUNT, SIZE = 0x651210, 0x96C6A8, 0x96C6B0, 0x1A8
TABLES, MONPROPS, MONPROP_SIZE = 0x744304, 0xC30, 0x138
NAME_LINKS = {"sound": 0x96C6B8, "type": 0x96C868, "prop": 0x96C85C, "ai": 0x96BCBC, "missile": 0x96C798, "treasure": 0x96C5E8, "sequence": 0x96C7AC}
CODE_LINKS = {"mode": 0x96BC5C, "element": 0x96BC4C}
DIFFICULTIES = ("", "(N)", "(H)")
FLAGS = {"isSpawn": 1, "isMelee": 2, "noRatio": 4, "opendoors": 8, "boss": 0x40, "primeevil": 0x80, "npc": 0x100, "interact": 0x200, "inTown": 0x400, "lUndead": 0x800,
         "hUndead": 0x1800,                  # either kind: d2d keeps lUndead and the two together
         "demon": 0x2000, "flying": 0x4000, "killable": 0x8000, "switchai": 1 << 16, "nomultishot": 1 << 17, "neverCount": 1 << 18, "deathDmg": 1 << 20, "zoo": 1 << 22,
         "NoShldBlock": 1 << 26, "noAura": 1 << 27, "rangedtype": 1 << 28}
NUMBERS = {"PartyMin": ("B", 0x2C), "PartyMax": ("B", 0x2D), "Rarity": ("B", 0x2E), "MinGrp": ("B", 0x2F), "MaxGrp": ("B", 0x30), "sparsePopulate": ("B", 0x31),
           "Velocity": ("h", 0x32), "Run": ("h", 0x34), "Align": ("B", 0x4C), "TransLvl": ("B", 0x4D), "threat": ("B", 0x4E), "TCQuestId": ("B", 0x9E),
           "TCQuestCP": ("B", 0x9F), "Crit": ("B", 0xA6), "DamageRegen": ("i", 0x1A0), "spawnx": ("b", 0x22), "spawny": ("b", 0x23)}
# A column's (form, offset) at normal; the next difficulty's cell follows it.
BY_DIFFICULTY = {"Level": ("h", 0xAA), "MinHP": ("h", 0xB0), "MaxHP": ("h", 0xB6), "AC": ("h", 0xBC), "Exp": ("h", 0xD4), "A1MinD": ("h", 0xDA),
                 "A1MaxD": ("h", 0xE0), "A1TH": ("h", 0xC2), "A2MinD": ("h", 0xE6), "A2MaxD": ("h", 0xEC), "A2TH": ("h", 0xC8), "S1MinD": ("h", 0xF2),
                 "S1MaxD": ("h", 0xF8), "S1TH": ("h", 0xCE), "aidel": ("B", 0x4F), "aidist": ("B", 0x52), **{f"aip{at}": ("h", 0x50 + 6 * at) for at in range(1, 9)},
                 **{f"Res{name}": ("h", 0x144 + 6 * at) for at, name in enumerate(("Dm", "Ma", "Fi", "Li", "Co", "Po"))},
                 "ToBlock": ("B", 0xA3), "Drain": ("B", 0xA0), "coldeffect": ("b", 0x168),
                 **{f"El{at + 1}{name}": (form, first + size * at) for at in range(3)
                    for name, form, first, size in (("Pct", "B", 0x104, 3), ("MinD", "h", 0x10E, 6), ("MaxD", "h", 0x120, 6), ("Dur", "h", 0x132, 6))}}


def title(name, tail):
    """A column of the header, which spells these two its own way."""
    return name.replace("M", "m", 1) if name in ("MinHP", "MaxHP") and not tail else name + tail


KINDS = {"fire": "fire", "ltng": "ltng", "cold": "cold", "frze": "cold", "pois": "pois", "mag": "mag", "life": "life", "mana": "mana", "stam": "stam",
         "stun": "stun", "rand": "rand", "": "-"}
COLUMNS = ["Id", "BaseId", "NextInClass", "NameStr", "DescStr", "Code", "MonSound", "UMonSound", "MonType", "MonProp", "AI", "spawn", "spawnmode",
           "minion1", "minion2", "placespawn", *FLAGS, *NUMBERS, "MissA1", "MissA2", "MissS1", "MissC",
           *(f"TreasureClass{at}{tail}" for at in range(1, 5) for tail in DIFFICULTIES), *(title(name, tail) for name in BY_DIFFICULTY for tail in DIFFICULTIES),
           *(f"El{at}{name}" for at in range(1, 4) for name in ("Mode", "Type")),
           *(f"{name}{at}{tail}" for at in range(1, 9) for name, tail in (("Skill", ""), ("Sk", "mode"), ("Sk", "lvl")))]


def numbered(first, high=32767):
    """Every per difficulty column its own number, a byte's kept under 128."""
    return {title(name, tail): (first + 7 * at + rank) % (100 if form in "bB" else high) + 1
            for at, (name, (form, _)) in enumerate(BY_DIFFICULTY.items()) for rank, tail in enumerate(DIFFICULTIES)}


# The Ids, and the names the cells hold, are the game's; the numbers and which row has what are made up.
MADE = {"MonStats": _excel_loader.made_table(
    COLUMNS,
    {"Id": "zombie1", "BaseId": "fallen1", "NextInClass": "imp3", "NameStr": "Zombie", "DescStr": "Fallen", "Code": "QZ", "MonSound": "imp",
     "UMonSound": "succubus", "MonType": "demon", "MonProp": "mephisto", "AI": "Imp", "spawn": "skeleton1", "spawnmode": "S1", "minion1": "fallen2",
     "minion2": "brute1", "placespawn": 1, **dict.fromkeys(FLAGS, 1), "lUndead": 0, **{name: 3 + 2 * at for at, name in enumerate(NUMBERS)}, "MissA1": "arrow",
     "MissA2": "bolt", "MissS1": "spike1", "MissC": "icebolt", **numbered(200),
     **{f"TreasureClass{at}{tail}": f"Act {at} {what} {letter}" for at, what in enumerate(("H2H", "Cast", "Champ", "Unique"), 1) for tail, letter in zip(DIFFICULTIES, "ABA", strict=True)},
     "El1Mode": "A1", "El1Type": "fire", "El2Mode": "S1", "El2Type": "frze", "El3Mode": "SC", "El3Type": "stun",
     **{f"Skill{at}": name for at, name in enumerate(("Fire Bolt", "Teleport", "Jab", "Meteor", "Blizzard", "Smite", "Charge", "Nova"), 1)},
     **{f"Sk{at}mode": mode for at, mode in enumerate(("S1", "seq_nestlay", "SC", "A2", "S2", "S3", "S4", "KB"), 1)},
     **{f"Sk{at}lvl": 9 * at for at in range(1, 9)}},
    # Blank but for the edges: the most a field holds, the least, El kinds with no damage field, a mode with no skill.
    {"Id": "fallen3", "BaseId": "fallen1", "NameStr": "no such key", "DescStr": "", "Code": "QF", "AI": "Idle", "minHP": 32767, "maxHP": -32768,
     "ResFi": -1, "ResCo(H)": -100, "coldeffect": -128, "coldeffect(N)": 127, "Drain": 255, "ToBlock(H)": 255, "Crit": 255, "Rarity": 255, "Velocity": 0,
     "Run": 32767, "spawnx": -128, "spawny": 127, "DamageRegen": -1, "hUndead": 1, "El1Mode": "A2", "El1Type": "rand", "El2Mode": "A2", "El2Type": "burn",
     "El3Type": "mana", "Skill2": "Fire Bolt", "Sk2mode": "RN", "Sk2lvl": 255, "Sk3mode": "S1", "isSpawn": 0},
    {"Id": "imp2", "BaseId": "imp1", "NextInClass": "imp1", "Code": "QI", "AI": "Imp", "Velocity": 9, "Run": 15, "MonSound": "imp", "lUndead": 1,
     "El1Mode": "GH", "El1Type": "life", "El2Mode": "WL", "El2Type": "stam", "El3Mode": "NU", "El3Type": "mag", "placespawn": 1, "minion2": "imp1"})}
OTHER = {"BaseId": "imp1", "NextInClass": "imp4", "NameStr": "Fallen", "DescStr": "Zombie", "Code": "QY", "MonSound": "zombie", "UMonSound": "imp",
         "MonType": "undead", "MonProp": "blunderbore", "AI": "Idle", "spawn": "brute1", "spawnmode": "S2", "minion1": "fallen3", "minion2": "fallen2",
         "MissA1": "bolt", "MissA2": "arrow", "MissS1": "arrow", "MissC": "arrow", "El1Type": "cold", "El2Type": "ltng", "El3Type": "pois",
         **{f"TreasureClass{at}{tail}": "Act 5 H2H A" for at in range(1, 5) for tail in DIFFICULTIES}, **{f"El{at}Mode": "S2" for at in range(1, 4)},
         **{f"Skill{at}": "Zeal" for at in range(1, 9)}, **{f"Sk{at}mode": "GH" for at in range(1, 9)}, **dict.fromkeys(("placespawn", *FLAGS), "0"), "lUndead": "1"}
names_of = {}                        # a run from the .bin keeps no names: the .txt run's


def names(loaders):
    if not names_of:
        for what, link in NAME_LINKS.items():
            names_of[what] = {row: name.lower() for row, name in loaders.names(link).items()}
        for what, link in CODE_LINKS.items():
            names_of[what] = loaders.codes(link)
        names_of["property"] = loaders.properties
        names_of["mode"][-1] = names_of["element"][-1] = "-"
    return names_of


def rows_of(loaders, tables):
    """(row, record) of every row, or of the made-up ones."""
    e = loaders.e
    rows, count = e.r32(ROWS), e.r32(COUNT)
    ids = [row[0] for row in cells(loaders.text("MonStats"))[1:] if row[0] != "Expansion"]
    assert len(ids) == count, (len(ids), count)
    wanted = {row[0] for row in cells(_excel_loader.table_bytes(tables["MonStats"]))[1:]} if tables else set(ids)
    return [(row, e.read(rows + row * SIZE, SIZE)) for row in range(count) if ids[row] in wanted]


def dump(loaders, tables):
    if tables:
        assert set(COLUMNS) <= set(cells(loaders.text("MonStats"))[0])       # spelt as the header has them
        loaders.load(LOAD_MONSTATS, {"MonStats": merged(loaders.text("MonStats"), tables["MonStats"])}, 0)
    known, e = names(loaders), loaders.e
    lines = []
    for row, record in rows_of(loaders, tables):
        def of(form, at, record=record):
            return struct.unpack_from("<" + form, record, at)[0]

        def named(what, at, known=known, of=of):
            return "-" if of("h", at) < 0 else known[what][of("h", at)] or "-"
        mon_prop, props = of("h", 0x1A), []
        for difficulty in range(3):
            place = e.r32(e.r32(TABLES) + MONPROPS) + mon_prop * MONPROP_SIZE + 4 + 0x60 * difficulty
            codes = [e.s32(place + 0x10 * at) if mon_prop >= 0 else -1 for at in range(6)] + [-1]
            props.append("+".join(known["property"][code] for code in codes[:codes.index(-1)]) or "-")
        code = record[0x10:0x14].decode("latin-1").rstrip(" \0")
        flags = of("I", 0xC)
        spawn = of("h", 0x20) if flags >> 23 & 1 else -1
        lines.append(f"names {row} code {code} base {of('h', 2)} next {of('h', 4)} string {of('H', 6):x} label {of('H', 8):x} sound {named('sound', 0x14)}"
                     f" boss {named('sound', 0x16)} type {named('type', 0x1C)} props {' '.join(props)} ai {named('ai', 0x1E)} spawn {of('h', 0x20)} {spawn}"
                     f" {known['mode'][of('b', 0x24)]} minions {of('h', 0x26)} {of('h', 0x28)} missiles {' '.join(named('missile', at) for at in (0x3A, 0x3C, 0x3E, 0x46))}")
        lines.append(f"flags {row} " + "".join(str(int(flags & bits > 0)) for bits in FLAGS.values()))
        lines.append(f"numbers {row} {' '.join(str(of(*where)) for where in NUMBERS.values())} moves {of('h', 0x36)} {of('h', 0x38)}")
        skills = []
        for at in range(8):
            skill, mode = of("h", 0x170 + 2 * at), of("b", 0x180 + at)
            # A mode without a skill is left at 0: d2d keeps its text, and reads it with the skill alone.
            shown = "-" if skill < 0 else known["sequence"][of("h", 0x188 + 2 * at)] if of("h", 0x188 + 2 * at) >= 0 else known["mode"][mode]
            skills.append(f"{skill}/{shown}/{record[0x198 + at]}")
        elements = [f"{known['mode'][of('b', 0xFE + at)]}/{KINDS.get('' if of('b', 0x101 + at) < 0 else known['element'][of('b', 0x101 + at)], 'other')}" for at in range(3)]
        lines.append(f"skills {row} {' '.join(skills)} elements {' '.join(elements)}")
        for difficulty, word in enumerate(("easy", "nightmare", "hell")):
            values = " ".join(str(of(form, at + difficulty * (2 if form == "h" else 1))) for form, at in BY_DIFFICULTY.values())
            lines.append(f"{word} {row} {values} treasure " + ", ".join(named("treasure", 0x86 + 8 * difficulty + 2 * at) for at in range(4)))
    return lines


def mutations(loaders):
    columns = [title for title in COLUMNS if title != "Id"]
    for title, tables in _excel_loader.changed_cells(MADE, "MonStats", 1, columns=columns, other=OTHER):
        yield title, dump(loaders, tables)


if __name__ == "__main__":
    _excel_loader.main(__doc__, "load_monstats.py", "load_monstats_cases.inc", MADE, dump, mutations,
                       stale={"names 707 ": "string"})     # Lilith's NameStr: 0x1506 in the .bin
