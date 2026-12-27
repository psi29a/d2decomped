# SPDX-License-Identifier: GPL-3.0-or-later
"""What a hired merc takes from the hand, by game.exe's FUN_0054d230 and FUN_0062eaf0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python merc_wear.py gen 20000 1 > cases.txt
    uv run python merc_wear.py game cases.txt > g.txt
    ../../build/tests/test_merc_wear_class --cases cases.txt | grep wear= | diff g.txt -
    uv run python merc_wear.py --mutation-check

FUN_0054d230 (C->S 0x61 with an item in hand) and the requirement test it ends
in, FUN_0062eaf0, run for real, with FUN_006280a0 (the item's flags). Hooked,
answering from the game's own ItemTypes / Weapons / Armor tables: the ItemTypes
test FUN_00629bb0, the two-hander test FUN_006289c0, the item record
FUN_006335f0 (+0x10a ReqStr, +0x10c ReqDex), its type FUN_0062b400 and class
FUN_0062c0b0, the required level FUN_0062b5b0 (the base's levelreq), the unit
stats FUN_00625480, stat 91 FUN_00625500 (none), the merc's MonStats row
FUN_00463900, the equip FUN_0054ced0, the drink FUN_005bf240 with FUN_0055eea0
and FUN_0063c180, and the voice FUN_00553380 (their arguments asserted).

A case line is `seq code class str dex level flags`: the item's code, the merc's
MonStats row and stats, the item's flags (0x10 identified, 0x100 broken,
0x400000 ethereal). An answer is `seq wear=0|1`; a potion (drunk) is wear=0.
"""
# gaps-runs: 0x54d230 0x62eaf0
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESI

MERC_GIVE = 0x54D230
IDENTIFIED, BROKEN, ETHEREAL = 0x10, 0x100, 0x400000
CLASSES = ("ama", "sor", "nec", "pal", "bar", "dru", "ass")
MERCS = (271, 338, 359, 560, 561, 150)
MUTANTS = ("no_class_check", "barbarian_class_any", "two_handed_sword", "broken_ok", "unidentified_ok")


def need(cond, what):
    """Stop the run on something the reading doesn't expect (python -O keeps it)."""
    if not cond:
        raise SystemExit(f"merc_wear: {what}")


def table(name):
    """A game table's rows as dicts, the Expansion separator dropped."""
    lines = emu.mpq_cache().read("data\\global\\excel\\" + name).decode("latin-1").split("\r\n")
    head = lines[0].split("\t")
    return [dict(zip(head, line.split("\t"))) for line in lines[1:] if line and line.split("\t")[0] != "Expansion"]


class Tables:
    """ItemTypes rows by index, and the armor and weapon rows by code."""

    def __init__(self):
        """Read the three tables."""
        self.types = table("ItemTypes.txt")
        self.index = {row["Code"]: at for at, row in enumerate(self.types) if row["Code"]}
        self.items = {}
        for name in ("Weapons.txt", "Armor.txt", "Misc.txt"):
            for row in table(name):
                if row.get("code") and row.get("type"):
                    self.items[row["code"]] = row

    def chain(self, code, seen=None):
        """The type and every type it is a kind of (Equiv1 / Equiv2)."""
        seen = set() if seen is None else seen
        if code and code in self.index and code not in seen:
            seen.add(code)
            row = self.types[self.index[code]]
            self.chain(row["Equiv1"], seen)
            self.chain(row["Equiv2"], seen)
        return seen

    def cls(self, code):
        """The item's own type's Class column, 7 for none."""
        named = self.types[self.index[self.items[code]["type"]]]["Class"]
        return CLASSES.index(named) if named in CLASSES else 7

    def number(self, code, column):
        """A numeric column of an item's row, 0 when blank."""
        return int(self.items[code].get(column) or 0)


def gen(tables, count, seed):
    """Armor, weapons and potions against every merc, the stats about the requirement."""
    rng = random.Random(seed)
    worn = sorted(code for code, row in tables.items.items() if "reqstr" in row)
    potions = ("hp1", "mp3", "yps", "wms")
    for seq in range(count):
        code = rng.choice(potions) if rng.random() < 0.03 else rng.choice(worn)
        need_str, need_dex = tables.number(code, "reqstr"), tables.number(code, "reqdex")
        level = tables.number(code, "levelreq")
        flags = IDENTIFIED
        flags &= ~IDENTIFIED if rng.random() < 0.05 else ~0
        flags |= BROKEN if rng.random() < 0.05 else 0
        flags |= ETHEREAL if rng.random() < 0.1 else 0
        roll = lambda needed: max(0, needed + rng.choice((-11, -10, -1, 0, 1, 50))) if rng.random() < 0.4 else needed + 300
        yield (f"{seq} {code} {rng.choice(MERCS)} {roll(need_str)} {roll(need_dex)} "
               f"{max(1, level + rng.choice((-1, 0, 20)))} {flags}")


class Game:
    """game.exe with a player, a merc and an item."""

    def __init__(self, tables, exe=None):
        """Plant the units and hook the leaves."""
        e = self.e = emu.Emu(exe=exe)
        self.tables = tables
        self.game, self.player, self.merc = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        self.item, self.data, self.record = e.alloc(0x100), e.alloc(0x100), e.alloc(0x200)
        e.w32(self.game + 0x70, 1)
        e.w32(self.player + 0x60, 0x5555)
        e.w32(self.merc, 1)
        e.w32(self.item, 4)
        e.w32(self.item + 0x14, self.data)
        self.case, self.events = None, []
        reg = e.mu.reg_read

        def is_item():
            """The stack's first argument is the case's item."""
            need(e.arg(0) == self.item, "not the item")

        def types(_):
            """FUN_00629bb0(item, ItemTypes row)."""
            is_item()
            code = self.case[0]
            return int(self.tables.types[e.arg(1)]["Code"] in self.tables.chain(self.tables.items[code]["type"]))

        def two_handed(_):
            """FUN_006289c0(item): Weapons.txt 2handed."""
            is_item()
            return self.tables.number(self.case[0], "2handed")

        def stat(_):
            """FUN_00625480(merc, stat, param): strength, dexterity, level."""
            need(e.arg(0) == self.merc, "stat unit")
            return {0: self.case[2], 2: self.case[3], 12: self.case[4]}[e.arg(1)]

        def level(_):
            """FUN_0062b5b0: the item's required level."""
            return self.tables.number(self.case[0], "levelreq")

        def voice(_):
            """FUN_00553380(player), the merc in ECX, the sound in EDX."""
            need((reg(UC_X86_REG_ECX), e.arg(0)) == (self.merc, self.player), "voice args")
            self.events.append(("voice", reg(UC_X86_REG_EDX)))
            return 0

        def equip(_):
            """FUN_0054ced0(player, item), the game in ESI, the merc in EDI."""
            need((reg(UC_X86_REG_ESI), reg(UC_X86_REG_EDI)) == (self.game, self.merc), "equip registers")
            need((e.arg(0), e.arg(1)) == (self.player, self.item), "equip args")
            self.events.append(("equip",))
            return 1

        def drink(_):
            """FUN_005bf240: the merc drinks."""
            self.events.append(("drink",))
            return 0

        e.hook(0x629BB0, types, 2)
        e.hook(0x6289C0, two_handed, 1)
        e.hook(0x6335F0, lambda _: self.record, 1)
        e.hook(0x62B400, lambda _: self.tables.index[self.tables.items[self.case[0]]["type"]], 1)
        e.hook(0x62C0B0, lambda _: self.tables.cls(self.case[0]), 1)
        e.hook(0x62B5B0, level, 0)
        e.hook(0x625480, stat, 3)
        e.hook(0x625500, lambda _: 0, 3)
        e.hook(0x463900, lambda _: self.case[1], 0)
        e.hook(0x553380, voice, 1)
        e.hook(0x54CED0, equip, 2)
        e.hook(0x5BF240, drink, 4)
        e.hook(0x55EEA0, lambda _: 0, 1)
        e.hook(0x63C180, lambda _: 0, 2)

    def run(self, code, merc_class, strength, dexterity, level, flags):
        """One FUN_0054d230: (its return, the events)."""
        e = self.e
        self.case, self.events = (code, merc_class, strength, dexterity, level), []
        e.w32(self.merc + 4, merc_class)
        e.mu.mem_write(self.record + 0x10A, struct.pack("<HH", self.tables.number(code, "reqstr"),
                                                         self.tables.number(code, "reqdex")))
        e.w32(self.data + 0x18, flags)
        got = e.call(MERC_GIVE, self.game, self.player, ecx=self.merc, regs={"eax": self.item}, limit=100000)
        return got, self.events


def answers(tables, lines, exe=None):
    """game.exe's answer to each case line."""
    game = Game(tables, exe)
    for text in lines:
        seq, code, *numbers = text.split()
        need(len(numbers) == 5, "a malformed case")
        got, events = game.run(code, *map(int, numbers))
        wear = ("equip",) in events
        need(got == int(wear or ("drink",) in events), f"case {seq}: {got} {events}")
        yield f"{seq} wear={int(wear)}"


def model(tables, case, mutant=None):
    """The reading: what FUN_0054d230 takes."""
    seq, code, merc, strength, dexterity, level, flags = case.split()
    merc, strength, dexterity, level, flags = map(int, (merc, strength, dexterity, level, flags))
    chain = tables.chain(tables.items[code]["type"])
    two = tables.number(code, "2handed")
    fits = bool(chain & {"tors", "helm"})
    fits |= merc == 271 and "bow" in chain
    fits |= merc == 338 and bool(chain & {"spea", "pole"})
    fits |= merc == 359 and ("shie" in chain or ("swor" in chain and not two))
    fits |= merc == 560 and (("axe" in chain and not two) or "phlm" in chain)
    fits |= merc == 561 and (("swor" in chain and (not two or mutant != "two_handed_sword")) or "phlm" in chain)
    cls = tables.cls(code)
    fits &= cls == 7 or mutant == "no_class_check" or (cls == 4 and (merc in (560, 561) or mutant == "barbarian_class_any"))
    less = 10 if flags & ETHEREAL else 0
    fits &= strength >= 1 and strength >= tables.number(code, "reqstr") - less
    fits &= dexterity >= 1 and dexterity >= tables.number(code, "reqdex") - less
    fits &= level >= tables.number(code, "levelreq")
    fits &= bool(flags & IDENTIFIED) or mutant == "unidentified_ok"
    fits &= not flags & BROKEN or mutant == "broken_ok"
    if chain & {"hpot", "apot", "wpot"}:
        fits = False
    return f"{int(seq)} wear={int(fits)}"


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    tables = Tables()
    if args == ["--mutation-check"]:
        cases = list(gen(tables, 20000, 3))
        got = list(answers(tables, cases, exe))
        wrong = [(g, c) for g, c in zip(got, cases) if g != model(tables, c)]
        need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
        print(f"ok: {len(cases)} merc wear cases, {sum(g.endswith('=1') for g in got)} worn")
        for mutant in MUTANTS:
            caught = sum(g != model(tables, c, mutant) for g, c in zip(got, cases))
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(tables, int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for answer in answers(tables, file, exe):
                print(answer)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
