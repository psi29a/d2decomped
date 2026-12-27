# SPDX-License-Identifier: GPL-3.0-or-later
"""A charge-up's landed hit adding its charge (FUN_005d3320), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python charge_add.py --mutation-check

The six charge-up rows of 1.14d's tables, each hit after hit at changing levels
and frames, the state's stat list kept between them. Hooked, with their
arguments checked: the list (FUN_006256b0, FUN_006251f0, FUN_006252d0,
FUN_00625ce0, its stats 0x627150 / FUN_00625d00 / FUN_00627030, its end
FUN_006260b0), the calc FUN_00646ca0 (auralencalc and aurastatcalc2: the
case's values), the socket props FUN_00626e10, the unit's event FUN_005417d0 and
state (0x639db0, FUN_00639e30).

Checked: the skill and level are written only when the list is made, the count
goes up to 3, the second stat (aurastat2) gains its calc with each new charge,
and every hit moves the end to frame + auralencalc and files event 12 there.
Not covered: the calcs' values, the list's end callback, the state's own code.

A case line is `skill level:frame:len:tohit...`; an answer is
`level count tohit end` after each hit.
"""
# gaps-runs: 0x5d3320
import random
import sys

import drlg

ADD = 0x5D3320
STAT_SKILL, STAT_LEVEL = 0x15E, 0x15F
MUTANTS = ("level_updated", "no_cap", "end_kept_at_cap", "tohit_at_cap", "tohit_set")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"charge_add: {what}")


def signed(value):
    """A 16-bit field as the game reads it."""
    return value - 0x10000 if value >= 0x8000 else value


class Game:
    """game.exe with its tables loaded, a game, a unit, and one state list."""

    def __init__(self):
        """Read the charge-up rows and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        rows, count = e.r32(tables + 0xB98), e.r32(tables + 0xBA0)
        self.rows = {}
        for skill in range(count):
            row = rows + skill * 0x23C
            state = signed(e.r16(row + 0x80))
            if 122 <= state <= 127 and e.r32(row + 4) & 4:
                self.rows[skill] = {"state": state, "count": signed(e.r16(row + 0x54)), "extra": signed(e.r16(row + 0x56)),
                                    "len": e.r32(row + 0x60), "calc": e.r32(row + 0x6C)}
        need(len(self.rows) == 6, f"six charge-up rows: {sorted(self.rows)}")
        self.game, self.unit = e.alloc(0x200), e.alloc(0x200)
        self.now = {}
        stats = lambda: self.now["list"]["stats"]

        def calc(e):
            """FUN_00646ca0: auralencalc or aurastatcalc2."""
            row = self.rows[self.now["skill"]]
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, self.now["skill"], self.now["level"]), "calc args")
            need(e.arg(1) in (row["len"], row["calc"]), f"calc offset {e.arg(1):x}")
            return self.now["len" if e.arg(1) == row["len"] else "tohit"]

        def find(e):
            """FUN_006256b0: the unit's list for the state."""
            need((e.arg(0), e.arg(1)) == (self.unit, self.rows[self.now["skill"]]["state"]), "find args")
            return 0x10000 if self.now["list"] else 0

        def make(e):
            """FUN_006251f0: a new list, kind 2, to end at the frame given."""
            need(e.arg(1) == 2 and e.arg(2) == self.now["frame"] + self.now["len"], "make args")
            self.now["list"] = {"stats": {}, "end": e.arg(2)}
            return 0x10000

        def put(e):
            """0x627150: a stat set."""
            need(e.arg(0) == 0x10000 and e.arg(3) == 0, "set args")
            stats()[e.arg(1)] = e.arg(2)
            return 0

        def add(e):
            """FUN_00627030: a stat added to."""
            need(e.arg(0) == 0x10000 and e.arg(3) == 0, "add args")
            stats()[e.arg(1)] = stats().get(e.arg(1), 0) + e.arg(2)
            return 0

        def get(e):
            """FUN_00625d00: a stat read."""
            need(e.arg(0) == 0x10000 and e.arg(2) == 0, "get args")
            return stats().get(e.arg(1), 0)

        def end(e):
            """FUN_006260b0: the list's end frame."""
            need(e.arg(0) == 0x10000, "end args")
            self.now["list"]["end"] = e.arg(1)
            return 0

        def event(e):
            """FUN_005417d0: event 12 at the end frame."""
            need((e.arg(0), e.arg(1)) == (0xC, self.now["list"]["end"]), "event args")
            self.now["events"] += 1
            return 0

        e.hook(0x646CA0, calc, 4)
        e.hook(0x6256B0, find, 2)
        e.hook(0x6251F0, make, 5)
        e.hook(0x6252D0, lambda e: 0, 2)
        e.hook(0x625CE0, lambda e: 0, 2)
        e.hook(0x626E10, lambda e: 0, 3)
        e.hook(0x627150, put, 4)
        e.hook(0x627030, add, 4)
        e.hook(0x625D00, get, 3)
        e.hook(0x6260B0, end, 2)
        e.hook(0x5417D0, event, 4)
        e.hook(0x639DB0, lambda e: 0, 3)
        e.hook(0x639E30, lambda e: 0, 3)

    def answer(self, line):
        """One FUN_005d3320 per hit on a case line."""
        skill, *hits = line.split()
        skill = int(skill)
        row, e = self.rows[skill], self.e
        self.now = {"skill": skill, "list": None, "events": 0}
        out = []
        for at, hit in enumerate(hits):
            level, frame, length, tohit = map(int, hit.split(":"))
            self.now.update(level=level, frame=frame, len=length, tohit=tohit)
            e.w32(self.game + 0xA8, frame)
            need(e.call(ADD, self.game, skill, level, row["state"], row["count"], regs={"ebx": self.unit}) == 1, "refused")
            stats = self.now["list"]["stats"]
            need(stats[STAT_SKILL] == skill, "skill stat")
            need(self.now["events"] == at + 1, "an event a hit")
            out.append(f"{stats[STAT_LEVEL]} {stats[row['count']]} {stats.get(row['extra'], 0)} {self.now['list']['end']}")
        return " | ".join(out)


def model(line, rows, mutant=None):
    """The reading: the first hit's level, up to three charges, the extra stat summed, the end moved each hit."""
    skill, *hits = line.split()
    row = rows[int(skill)]
    stored = count = extra = end = 0
    out = []
    for at, hit in enumerate(hits):
        level, frame, length, tohit = map(int, hit.split(":"))
        if at == 0 or mutant == "level_updated":
            stored = max(stored, level) if mutant == "level_updated" else level
        grows = count < 3 or mutant == "no_cap"
        if not (mutant == "end_kept_at_cap" and not grows):
            end = frame + length
        if grows:
            count += 1
        if (grows or mutant == "tohit_at_cap") and row["extra"] >= 0:
            extra = tohit if mutant == "tohit_set" else extra + tohit
        out.append(f"{stored} {count} {extra} {end}")
    return " | ".join(out)


def gen(rows, count, seed):
    """Every row, one to six hits, levels rising and falling past 20."""
    rng = random.Random(seed)
    for _ in range(count):
        frame, hits = 100, []
        for _hit in range(rng.randrange(1, 7)):
            frame += rng.randrange(1, 300)
            hits.append(f"{rng.choice((1, 20, 25))}:{frame}:{rng.choice((1, 375))}:{rng.choice((0, 50, 70))}")
        yield " ".join([str(rng.choice(sorted(rows)))] + hits)


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(game.rows, 1000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.rows)) for c, g in zip(cases, got) if g != model(c, game.rows)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} charge sequences")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.rows, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] != ["--mutation-check"]:
        sys.exit(__doc__)
    mutation_check()


if __name__ == "__main__":
    main()
