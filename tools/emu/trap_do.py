# SPDX-License-Identifier: GPL-3.0-or-later
"""The traps' do (FUN_005d6170 with FUN_005d5e10), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python trap_do.py --mutation-check
    uv run python trap_do.py inc 60 1 > ../../tests/trap_do_cases.inc

Skills.txt row 261 of 1.14d's tables, its InTown bit varied. Hooked, with
their arguments checked: the point FUN_0056d2c0, the summon's class
FUN_0056e620, petmax FUN_00646ca0, the owner FUN_0058f0d0, the room
FUN_00620bb0 / FUN_00463740 / FUN_0061ab00, the unit's making FUN_0056d940 (its
record read), its level FUN_005c49e0, its stats FUN_005c4470, and FUN_005543b0,
FUN_005a7e60, FUN_005a7c20.

Checked: unit flag +0xc4 0x40; no point, a class outside MonStats, a monster
caster with no owner, a point in no room near the owner, a town without InTown,
and a failed make each return 0 with nothing made; a monster caster's trap is
its owner's; the made unit's record and level-up (bonus 0, the skill level).
Not covered: a point of 0 (the unit's own spot), what the hooked calls compute.

A case line is `level caster point class room town intown made`, with caster 0
a player, 1 a monster with an owner, 2 one without; an answer is the calls in
order, the return and the caster's flag.
"""
# gaps-runs: 0x5d6170 0x5d5e10
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import drlg

DO, TRAP = 0x5D6170, 261
X, Y, CLASSES = 40, 50, (-1, 411, 733, 734, 900)
MUTANTS = ("town_ignores_bit", "monster_keeps_trap", "class_count_inclusive", "no_flag", "level_bonus_swapped")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"trap_do: {what}")


class Game:
    """game.exe with its tables loaded, the units and the hooks."""

    def __init__(self):
        """Read the row and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.row = e.r32(tables + 0xB98) + TRAP * 0x23C
        self.pettype = e.read(self.row + 0xBE, 1)[0]
        self.petmax_calc, self.f5 = e.r32(self.row + 0xC0), e.read(self.row + 5, 1)[0]
        need(e.r32(tables + 0xA80) == 734 and not self.f5 & 1, "1.14d's counts and row 261")
        self.game, self.caster, self.owner, self.pet, self.room = (e.alloc(0x200) for _ in range(5))
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def note(text):
            """One call, kept."""
            self.now["calls"].append(text)

        def point(e):
            """FUN_0056d2c0."""
            need(regs(e)[1] == self.caster, "point unit")
            e.w32(e.arg(0), X)
            e.w32(e.arg(1), Y)
            return self.now["point"]

        def klass(e):
            """FUN_0056e620."""
            need((e.arg(0), e.arg(1), e.arg(3), e.arg(4)) == (TRAP, self.now["level"], 0, 0), "class args")
            e.w32(e.arg(2), 7)
            return self.now["class"] & 0xFFFFFFFF

        def petmax(e):
            """FUN_00646ca0."""
            need((e.arg(0), e.arg(1), e.arg(2), e.arg(3)) == (self.caster, self.petmax_calc, TRAP, self.now["level"]), "petmax args")
            return 5

        def owner(e):
            """FUN_0058f0d0."""
            need(regs(e)[0] == self.caster, "owner unit")
            return self.owner if self.now["caster"] == 1 else 0

        def room_of(e):
            """FUN_00620bb0: the owner's room."""
            need(e.arg(0) == (self.owner if self.now["caster"] == 1 else self.caster), "room unit")
            return self.room

        def near(e):
            """FUN_00463740."""
            need(regs(e) == (self.room, X) and e.arg(0) == Y, "near args")
            return self.room if self.now["room"] else 0

        def town(e):
            """FUN_0061ab00."""
            need(e.arg(0) == self.room, "town room")
            return self.now["town"]

        def make(e):
            """FUN_0056d940: the record."""
            ecx, record = regs(e)
            need(ecx == self.game, "make game")
            words = [e.r32(record + 4 * k) for k in range(9)]
            master = {self.caster: "caster", self.owner: "owner"}[words[1]]
            note(f"make:{master}:{words[0]}:{words[2]}:{words[4]}:{words[5]},{words[6]}:{words[7]}:{words[8]}")
            return self.pet if self.now["made"] else 0

        def level(e):
            """FUN_005c49e0."""
            need(e.arg(0) == self.pet, "level pet")
            note(f"level:{e.arg(1)}:{e.arg(2)}")
            return 0

        def stats(e):
            """FUN_005c4470."""
            need((e.arg(0), e.arg(1), e.arg(3)) == (self.pet, TRAP, 0), "stats args")
            note(f"stats:{e.arg(2)}")
            return 0

        def reset(e):
            """FUN_005543b0."""
            need(regs(e)[0] == self.pet and e.arg(0) == 1, "reset args")
            return 0

        def mode(e):
            """FUN_005a7e60."""
            need((e.arg(0), e.arg(1)) == (self.pet, 7), "mode args")
            note("mode")
            return 0

        def start(e):
            """FUN_005a7c20."""
            need((e.arg(0), e.arg(2)) == (self.game, 1), "start args")
            note("start")
            return 0

        e.hook(0x56D2C0, point, 2)
        e.hook(0x56E620, klass, 5)
        e.hook(0x646CA0, petmax, 4)
        e.hook(0x58F0D0, owner, 0)
        e.hook(0x620BB0, room_of, 1)
        e.hook(0x463740, near, 1)
        e.hook(0x61AB00, town, 1)
        e.hook(0x56D940, make, 0)
        e.hook(0x5C49E0, level, 3)
        e.hook(0x5C4470, stats, 4)
        e.hook(0x5543B0, reset, 1)
        e.hook(0x5A7E60, mode, 3)
        e.hook(0x5A7C20, start, 3)

    def answer(self, line):
        """One FUN_005d6170 on a case line."""
        lvl, caster, point, cls, room, town, intown, made = map(int, line.split())
        e = self.e
        self.now = {"level": lvl, "caster": caster, "point": point, "class": cls, "room": room, "town": town, "made": made, "calls": []}
        e.mu.mem_write(self.row + 5, bytes([self.f5 | intown]))
        e.w32(self.caster, 1 if caster else 0)
        e.w32(self.caster + 0xC4, 0x10)
        e.w32(self.owner, 0)
        ret = e.call(DO, TRAP, lvl, ecx=self.game, edx=self.caster)
        return " ".join(self.now["calls"] + [f"ret:{ret}", f"flags:{e.r32(self.caster + 0xC4):x}"])


def model(line, pettype, mutant=None):
    """The reading: flag, point, class, owner, room, town, make, level, stats."""
    lvl, caster, point, cls, room, town, intown, made = map(int, line.split())
    flags = 0x10 if mutant == "no_flag" else 0x50
    calls, ret = [], 0
    count = 735 if mutant == "class_count_inclusive" else 734
    if point and 0 <= cls < count and (caster != 2 or mutant == "monster_keeps_trap") and room and (
            not town or (intown and mutant != "town_ignores_bit")):
        master = "owner" if caster == 1 and mutant != "monster_keeps_trap" else "caster"
        calls = [f"make:{master}:1:{cls}:7:{X},{Y}:{pettype}:5"]
        if made:
            swapped = mutant == "level_bonus_swapped"
            calls += [f"level:{lvl if swapped else 0}:{0 if swapped else lvl}", f"stats:{lvl}", "mode", "start"]
            ret = 1
    return " ".join(calls + [f"ret:{ret}", f"flags:{flags:x}"])


def gen(count, seed):
    """Levels about 1, 20 and over; each refusal now and then."""
    rng = random.Random(seed)
    for _ in range(count):
        yield " ".join(map(str, [rng.choice((1, 20, 25, 60)), rng.choice((0, 0, 0, 1, 2)), int(rng.random() < 0.9),
                                 rng.choice((411, 411, 411) + CLASSES), int(rng.random() < 0.85), int(rng.random() < 0.2),
                                 int(rng.random() < 0.2), int(rng.random() < 0.85)]))


def inc(count, seed):
    """The C++ test's frozen answers: whether a trap is made, and the skill level its level-up takes."""
    game = Game()
    print(f"// game.exe's FUN_005d6170 (tools/emu/trap_do.py inc {count} {seed}), a player out of town:")
    print("// { skill level, class in MonStats, traps made, the level-up's bonus level }")
    print("constexpr TrapCase kTrapCases[] = {")
    rows = set()
    for line in gen(count, seed):
        lvl, cls = int(line.split()[0]), int(line.split()[3])
        rows.add((lvl, int(0 <= cls < 734), cls))
    seen = set()
    for lvl, known, cls in sorted(rows):
        answer = game.answer(f"{lvl} 0 1 {cls} 1 0 0 1")
        made = answer.count("make:")
        bonus = int(answer.split("level:0:")[1].split()[0]) if made else 0
        if (lvl, known) not in seen:
            seen.add((lvl, known))
            print(f"    {{ {lvl}, {known}, {made}, {bonus} }},")
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    cases = list(gen(1000, 3))
    want = [model(c, game.pettype) for c in cases]
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, w) for c, g, w in zip(cases, got, want) if g != w]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} trap dos (row 261: pet type {game.pettype})")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.pettype, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    elif len(sys.argv) == 4 and sys.argv[1] == "inc":
        inc(int(sys.argv[2]), int(sys.argv[3]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
