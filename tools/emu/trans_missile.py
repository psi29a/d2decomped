# SPDX-License-Identifier: GPL-3.0-or-later
"""Which missile a monster's TransMissile do fires (srvdofunc 85, FUN_005cb0c0), by game.exe's own code on its own
loaded tables.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python trans_missile.py > g.txt
    ../../build/tests/test_trans_missile --cases g.txt
    uv run python trans_missile.py --mutation-check

game.exe loads every table (drlg.boot: FUN_00619300). For every MonStats row and every Skills row with srvdofunc 85,
FUN_005cb0c0 runs on a monster of that class, with FUN_006510c0 reading its TransLvl from the loaded MonStats.
Hooked (not the claim): the missile make (FUN_0056ecb0, its missile row read).

A line is `85 <MonStats row> <Skills row> <Missiles row, -1 none>`. The test compares d2d's pick for each monster
that has the skill (Skill1..8), the only casters d2d loads the row for. The numbers are the game's: print them,
don't commit them.
"""
import sys

import drlg

# gaps-runs: 005cb0c0 006510c0

DATA_TABLE, TRANS_MISSILE, DO_TRANS = 0x744304, 0x5CB0C0, 85
RECORD_SIZE = 0x23C


class Game:
    def __init__(self):
        from unicorn.x86_const import UC_X86_REG_EDX

        self.e = e = drlg.boot()
        table = e.r32(DATA_TABLE)
        self.skill_table, self.skills, self.monsters = e.r32(table + 0xB98), e.r32(table + 0xBA0), e.r32(table + 0xA80)
        self.unit = e.alloc(0x200)
        self.fired = -1

        def make(h):
            self.fired = h.mu.reg_read(UC_X86_REG_EDX)
            return 1
        e.hook(0x56ECB0, make, 7)

    def rows_of(self, do_func):
        """The loaded Skills rows with this srvdofunc (+0x2e, a word)."""
        return [skill for skill in range(self.skills)
                if int.from_bytes(self.e.read(self.skill_table + skill * RECORD_SIZE + 0x2E, 2), "little") == do_func]

    def fire(self, monster, skill):
        e = self.e
        e.w32(self.unit, 1)
        e.w32(self.unit + 4, monster)
        self.fired = -1
        e.call(TRANS_MISSILE, skill, 1, ecx=0x1000, edx=self.unit)
        return self.fired

    def lines(self):
        for skill in self.rows_of(DO_TRANS):
            for monster in range(self.monsters):
                yield f"85 {monster} {skill} {self.fire(monster, skill)}"


def mutation_check():
    """Each mutant changes one loaded value; a run that matches the plain one anyway fails the check."""
    game = Game()
    e = game.e
    plain = list(game.lines())
    if not any(not line.endswith(" -1") for line in plain):
        raise SystemExit("trans_missile: nothing was fired")
    stats = e.r32(0x96C6A8)
    for name, offset in (("every TransLvl one higher", 0x4B),):
        for monster in range(game.monsters):
            at = stats + monster * 0x1A8 + offset
            e.mu.mem_write(at, bytes([(e.read(at, 1)[0] + 1) & 0xFF]))
        if list(game.lines()) == plain:
            raise SystemExit(f"mutant not caught: {name}")
        print(f"caught: {name}")
    for skill in game.rows_of(DO_TRANS):
        at = game.skill_table + skill * RECORD_SIZE + 0x48
        e.mu.mem_write(at, ((int.from_bytes(e.read(at, 2), "little") + 1) & 0xFFFF).to_bytes(2, "little"))
    moved = list(game.lines())
    if moved == plain:
        raise SystemExit("mutant not caught: srvmissilea one row on")
    print("caught: srvmissilea one row on")


def main():
    args = sys.argv[1:]
    if args == ["--mutation-check"]:
        mutation_check()
    elif not args:
        for line in Game().lines():
            print(line)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
