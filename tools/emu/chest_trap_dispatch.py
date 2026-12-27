# SPDX-License-Identifier: GPL-3.0-or-later
"""Chest traps 8 (undead) and 5 / 7 (fires), by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2
    uv run python chest_trap_dispatch.py gen 20000 1 > cases.txt
    uv run python chest_trap_dispatch.py game cases.txt > g.txt
    ../../build/tests/test_chest_trap_undead --cases cases.txt | diff g.txt -
    uv run python chest_trap_dispatch.py inc 300 1 > ../../tests/chest_trap_cases.inc   # the test's fixture
    uv run python chest_trap_dispatch.py --mutation-check

gaps-runs lists the functions run: FUN_005822f0 (trap 8), its family
FUN_005474c0 with the act table FUN_006427f0 and the region getter
FUN_00547bb0, its spawn step FUN_00582280, the veto FUN_00582250 and the fires
FUN_00582380. Hooked, each answering from the case and with its arguments
checked: FUN_00620bb0 (room), FUN_0061a1b0 (level), FUN_00546fa0 (the object
seed), FUN_005b2490 (the spawn), FUN_00620870 (position), FUN_00619730 (the
room's rect), FUN_00555230 (make an object) and FUN_005540a0 (its mode).

A case line is `seq level seed hi ids...` (the level's id, the object seed and
the region's monster ids) and an answer `seq fam=F n=N seed=S,H`: the family
(-1: the veto, no trap), how many monsters trap 8 asks for and the object seed
after. That is what rules::trap_undead and World::spring_trap's count do.

The fires: 162 at the chest, then 160 one subtile east only while that x is in
the chest's room, both mode 2.
"""
# gaps-runs: 0x5822f0 0x5474c0 0x582280 0x582250 0x582380 0x6427f0 0x547bb0
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

TRAP8, FIRES, VETO, FAMILY = 0x5822F0, 0x582380, 0x582250, 0x5474C0
MONSTATS = 734
MUTANTS = ("act_zero", "count_one", "veto_off", "fire_east_always")
FAMILIES = (0, 5, 96, 170, 274, 379, 383, 387)


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"chest_trap_dispatch: {what}")


def act_of(level):
    """The 0-based act of a level id (the table at 0x6eb2f0)."""
    return 4 if level >= 109 else 3 if level >= 103 else 2 if level >= 75 else 1 if level >= 40 else 0


def family(ids, level, act=None):
    """The reading of FUN_005474c0: the first region monster in the act's chance family or one of six, else 234."""
    act = act_of(level) if act is None else act
    chance = 96 if act == 1 else 5
    for mid in ids:
        if chance <= mid < chance + 5:
            return chance
        for first in (0, 170, 274, 379, 383, 387):
            if first <= mid < first + 4:
                return first
    return 234


def gen(count, seed):
    """Levels of every act, object seeds and region lists (empty, family members, strangers)."""
    rng = random.Random(seed)
    edges = (1, 25, 39, 40, 41, 74, 75, 102, 103, 108, 109, 132)
    for seq in range(count):
        level = rng.choice(edges) if rng.random() < 0.6 else rng.randrange(1, 137)
        ids = []
        for _ in range(rng.randrange(0, 8)):
            kind = rng.random()
            if kind < 0.3:
                ids.append(rng.choice(FAMILIES) + rng.randrange(0, 6))
            else:
                ids.append(rng.randrange(0, MONSTATS))
        yield f"{seq} {level} {rng.getrandbits(32)} {rng.getrandbits(32)} {len(ids)} " + " ".join(map(str, ids))


class Game:
    """game.exe with a game, a chest, its room and the level's region list."""

    def __init__(self, exe=None):
        """Plant the structures the functions walk and hook what they call out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.chest, self.room = e.alloc(0x2000), e.alloc(0x100), e.alloc(0x100)
        self.rgn, self.tables, self.regions = e.alloc(0x2000), e.alloc(0x2000), e.alloc(0x40)
        self.region, self.lists, self.rng = e.alloc(0x40), e.alloc(0x400), e.alloc(8)
        e.w32(0x744304, self.tables)
        e.w32(self.tables + 0xA80, MONSTATS)
        e.w32(self.game + 0x10F0, self.rgn)
        self.now, self.spawns, self.made, self.modes = {}, [], [], []

        def room(e):
            """FUN_00620bb0: the chest's room."""
            need(e.arg(0) == self.chest, "room of another unit")
            return self.room if self.now.get("room", True) else 0

        def level(e):
            """FUN_0061a1b0: the room's level id."""
            need(e.arg(0) == self.room, "level of another room")
            return self.now["level"]

        def seed(e):
            """FUN_00546fa0: the object seed, asked with the game and the room."""
            need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (self.game, self.room), "seed args")
            return self.rng

        def spawn(e):
            """FUN_005b2490: one try at a monster, (game, unit) in ECX / EDX."""
            need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (self.game, self.chest), "spawn unit")
            self.spawns.append((e.arg(0), e.arg(1), e.s32(e.mu.reg_read(emu.UC_X86_REG_ESP) + 12), e.arg(3)))
            return self.now["places"].pop(0) if self.now["places"] else 1

        def position(e):
            """FUN_00620870: the chest's subtile."""
            need(e.arg(0) == self.chest, "position of another unit")
            e.mu.mem_write(e.arg(1), struct.pack("<ii", self.now["x"], self.now["y"]))
            return 0

        def rect(e):
            """FUN_00619730: the room's subtile rect."""
            need(e.arg(0) == self.room, "rect of another room")
            e.mu.mem_write(e.arg(1), struct.pack("<iiii", self.now["left"], self.now["top"], self.now["width"], 40))
            return 0

        def make(e):
            """FUN_00555230: make an object, ECX type, EDX class."""
            need((e.arg(2), e.arg(3), e.arg(4), e.arg(5), e.arg(6)) == (self.game, self.room, 1, 1, 0), "make args")
            need(e.mu.reg_read(UC_X86_REG_ECX) == 2, "not an object")
            self.made.append((e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
            return 0x1000 + len(self.made)

        def mode(e):
            """FUN_005540a0: the new object's mode in DL."""
            self.modes.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX) & 0xFF))
            return 0

        e.hook(0x620BB0, room, 1)
        e.hook(0x61A1B0, level, 1)
        e.hook(0x546FA0, seed, 0)
        e.hook(0x5B2490, spawn, 4)
        e.hook(0x620870, position, 2)
        e.hook(0x619730, rect, 2)
        e.hook(0x555230, make, 7)
        e.hook(0x5540A0, mode, 0)

    def plant(self, level, ids):
        """The level's region record (cache emptied) and monster list."""
        e = self.e
        e.w32(self.rgn + 0x48 + level * 4, self.region)
        e.w32(self.region + 0x1C, 0xFFFFFFFF)
        e.w32(self.game + 0xF0 + level * 4, self.lists)
        e.mu.mem_write(self.lists, bytes(0x400))
        e.mu.mem_write(self.lists + 0x10, bytes([len(ids)]))
        for at, mid in enumerate(ids):
            e.mu.mem_write(self.lists + 0x14 + at * 0x34, struct.pack("<h", mid))

    def trap8(self, level, seed, hi, ids, places=()):
        """FUN_005822f0 on the chest: (family it cached, monsters asked for, seed after)."""
        e = self.e
        self.plant(level, ids)
        self.now = {"level": level, "places": list(places)}
        self.spawns = []
        e.w32(self.rng, seed)
        e.w32(self.rng + 4, hi)
        e.call(TRAP8, ecx=self.game, edx=self.chest)
        fam = e.s32(self.region + 0x1C)
        for args in self.spawns:
            need(args[0] == fam and args[1] == 8 and args[3] == 0, f"spawn args {args}")
        return fam, self.spawns, (e.r32(self.rng), e.r32(self.rng + 4))

    def veto(self, fam, level, room=True):
        """FUN_00582250(family) with the room in EAX: nonzero lets the trap arm."""
        self.now = {"level": level}
        return self.e.call(VETO, fam, regs={"eax": self.room if room else 0}) & 0xFFFFFFFF

    def fires(self, x, y, left, width):
        """FUN_00582380 on the chest: ([(class, x, y)], [(unit, mode)])."""
        self.now = {"level": 1, "x": x, "y": y, "left": left, "top": y - 3, "width": width}
        self.made, self.modes = [], []
        self.e.call(FIRES, ecx=self.game, edx=self.chest)
        return self.made, self.modes


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line: FUN_005822f0, with the veto and spawn retries checked beside it."""
    game = Game(exe)
    for text in lines:
        seq, level, seed, hi, count, *ids = map(int, text.split())
        need(count == len(ids), "a malformed case")
        fam, spawns, after = game.trap8(level, seed, hi, ids)
        # every try succeeds: one call a monster at radius -1
        need(all(args[2] == -1 for args in spawns), f"case {seq}: radius {spawns}")
        veto = game.veto(fam, level)
        need(veto == (0 if fam == 234 and act_of(level) == 0 else 1), f"case {seq}: veto {veto} for {fam}")
        made = len(spawns)
        need(made == 0 if not veto else made in (1, 2), f"case {seq}: {made} monsters, veto {veto}")
        shown = -1 if not veto else fam
        yield f"{seq} fam={shown} n={made} seed={after[0]},{after[1]}"


def model(case, act=None):
    """The reading, line for line: the witness the mutation check compares."""
    seq, level, seed, hi, _count, *ids = map(int, case.split())
    step = seed * 0x6AC690C5 + hi
    fam = family(ids, level, act)
    vetoed = fam == 234 and (act_of(level) if act is None else act) == 0
    made = 0 if vetoed else (step & 1) + 1
    return f"{seq} fam={-1 if vetoed else fam} n={made} seed={step & 0xFFFFFFFF},{step >> 32}"


def spawn_retries(game):
    """FUN_00582280 tries radius -1, 1, then 3, stopping at the first that places."""
    for placed, want in (((1,), [-1]), ((0, 1), [-1, 1]), ((0, 0, 1), [-1, 1, 3]), ((0, 0, 0), [-1, 1, 3])):
        _fam, spawns, _seed = game.trap8(41, 2, 666, [96], places=placed)   # an even step: one monster
        need([args[2] for args in spawns] == want, f"retries {placed}: {spawns}")


def fire_cases(game, mutant=None):
    """FUN_00582380 over rooms whose edges fall on and around the chest."""
    wrong = total = 0
    for x in (100, 101, 139):
        for left, width in ((100, 40), (101, 1), (100, 1), (x + 1, 4), (x - 5, 6), (x - 5, 7), (x + 2, 8)):
            made, modes = game.fires(x, 200, left, width)
            want = [(0xA2, x, 200)]
            if mutant == "fire_east_always" or left <= x + 1 < left + width:
                want.append((0xA0, x + 1, 200))
            need(modes == [(0x1001 + at, 2) for at in range(len(made))], f"fire modes {modes}")
            total += 1
            wrong += made != want
    return total, wrong


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    cases = list(gen(1000, 3))
    got = list(answers(cases, exe))
    need(got == [model(case) for case in cases], "game.exe differs from the reading")
    game = Game(exe)
    spawn_retries(game)
    total, wrong = fire_cases(game)
    need(not wrong, "fires differ from the reading")
    print(f"ok: 1000 trap 8 cases, 4 retry cases, {total} fire cases")
    for mutant in MUTANTS:
        if mutant == "act_zero":
            caught = sum(g != model(c, act=0) for g, c in zip(got, cases))
        elif mutant == "count_one":
            caught = sum(g != model(c).replace("n=2", "n=1") for g, c in zip(got, cases))
        elif mutant == "veto_off":
            caught = sum(g != model(c).replace("fam=-1 n=0", "fam=234 n=1") for g, c in zip(got, cases))
        else:
            caught = fire_cases(game, mutant)[1]
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture: game.exe's answers to gen's cases."""
    cases = list(gen(count, seed))
    print(f"// game.exe's FUN_005822f0 (tools/emu/chest_trap_dispatch.py inc {count} {seed}): a case line, then its answer.")
    for case, answer in zip(cases, answers(cases, exe)):
        print(f'    {{ "{case}", "{answer}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers(file, exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
