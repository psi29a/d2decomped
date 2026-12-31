# SPDX-License-Identifier: GPL-3.0-or-later
"""Which missile a monster's TransMissile do fires (srvdofunc 85, FUN_005cb0c0), and the variant dos (148,
FUN_005cdfb0; 149, FUN_005ce0b0), by game.exe's own code on its own loaded tables.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python trans_missile.py > g.txt
    ../../build/tests/test_trans_missile --cases g.txt
    uv run python trans_missile.py --mutation-check

game.exe loads every table (drlg.boot: FUN_00619300). For every MonStats row and every Skills row with srvdofunc 85,
FUN_005cb0c0 runs on a monster of that class, with FUN_006510c0 reading its TransLvl from the loaded MonStats.
FUN_005cdfb0 and FUN_005ce0b0 run on a monster whose data holds each variant 0..3 (+0xe and +0xf), over the Skills
rows with srvdofunc 148 and 149.
Hooked (not the claim): the missile make (FUN_0056ecb0 / FUN_0056ee90, its missile row read) and the target
(FUN_00553540).

A line is `85 <MonStats row> <Skills row> <Missiles row, -1 none>`. The test compares d2d's pick for each monster
that has the skill (Skill1..8), the only casters d2d loads the row for. A variant do's line is
`148|149 <variant> <Skills row> <Missiles row>`. The numbers are the game's: print them,
don't commit them.
"""
import sys

import drlg

# gaps-runs: 005cb0c0 005cdfb0 005ce0b0 006510c0 0046ace0

DATA_TABLE, TRANS_MISSILE, DO_TRANS = 0x744304, 0x5CB0C0, 85
# srvdofunc: (the function, the monster data byte it adds)
VARIANT_DOS = {148: (0x5CDFB0, 0xE), 149: (0x5CE0B0, 0xF)}
RECORD_SIZE = 0x23C


class Game:
    """game.exe with its tables loaded and the missile make hooked."""
    def __init__(self):
        """Load the tables and plant the hooks."""
        from unicorn.x86_const import UC_X86_REG_EDX

        self.e = e = drlg.boot()
        table = e.r32(DATA_TABLE)
        self.skill_table, self.skills, self.monsters = e.r32(table + 0xB98), e.r32(table + 0xBA0), e.r32(table + 0xA80)
        self.unit, self.data, self.target = e.alloc(0x200), e.alloc(0x80), e.alloc(0x40)
        self.fired = -1

        def make(h):
            """The missile make: read its row."""
            self.fired = h.mu.reg_read(UC_X86_REG_EDX)
            return 1
        e.hook(0x56ECB0, make, 7)
        e.hook(0x56EE90, make, 7)
        e.hook(0x553540, lambda h: self.target, 2)

    def rows_of(self, do_func):
        """The loaded Skills rows with this srvdofunc (+0x2e, a word)."""
        return [skill for skill in range(self.skills)
                if int.from_bytes(self.e.read(self.skill_table + skill * RECORD_SIZE + 0x2E, 2), "little") == do_func]

    def fire(self, monster, skill):
        """FUN_005cb0c0 for a MonStats row casting `skill`."""
        e = self.e
        e.w32(self.unit, 1)
        e.w32(self.unit + 4, monster)
        self.fired = -1
        e.call(TRANS_MISSILE, skill, 1, ecx=0x1000, edx=self.unit)
        return self.fired

    def fire_variant(self, do_func, variant, skill):
        """A variant do on a monster of that variant."""
        e = self.e
        function, byte = VARIANT_DOS[do_func]
        e.w32(self.unit, 1)
        e.w32(self.unit + 0x14, self.data)
        e.mu.mem_write(self.data + byte, bytes([variant]))
        self.fired = -1
        e.call(function, skill, 1, ecx=0x1000, edx=self.unit)
        return self.fired

    def lines(self):
        """Every variant do, then every caster."""
        for do_func in VARIANT_DOS:
            for skill in self.rows_of(do_func):
                for variant in range(4):
                    yield f"{do_func} {variant} {skill} {self.fire_variant(do_func, variant, skill)}"
        for skill in self.rows_of(DO_TRANS):
            for monster in range(self.monsters):
                yield f"85 {monster} {skill} {self.fire(monster, skill)}"


def mutation_check():
    """Each mutant changes one loaded value; a run that matches the plain one anyway fails the check."""
    game = Game()
    e = game.e
    plain = list(game.lines())
    swapped = dict(VARIANT_DOS)
    VARIANT_DOS.update({148: (swapped[148][0], 0xF), 149: (swapped[149][0], 0xE)})
    if list(game.lines()) == plain:
        raise SystemExit("mutant not caught: the variant in the other byte")
    print("caught: the variant in the other byte")
    VARIANT_DOS.update(swapped)
    if not any(not line.endswith(" -1") for line in plain):
        raise SystemExit("trans_missile: nothing was fired")
    trans_levels = [e.r32(0x96C6A8) + monster * 0x1A8 + 0x4B for monster in range(game.monsters)]
    kept = [bytes(e.read(at, 1)) for at in trans_levels]
    for at, byte in zip(trans_levels, kept, strict=True):
        e.mu.mem_write(at, bytes([(byte[0] + 1) & 0xFF]))
    if list(game.lines()) == plain:
        raise SystemExit("mutant not caught: every TransLvl one higher")
    print("caught: every TransLvl one higher")
    for at, byte in zip(trans_levels, kept, strict=True):   # back, so the next mutant stands alone
        e.mu.mem_write(at, byte)
    if list(game.lines()) != plain:
        raise SystemExit("trans_missile: TransLvl not put back")
    for skill in game.rows_of(DO_TRANS):
        at = game.skill_table + skill * RECORD_SIZE + 0x48
        e.mu.mem_write(at, ((int.from_bytes(e.read(at, 2), "little") + 1) & 0xFFFF).to_bytes(2, "little"))
    moved = list(game.lines())
    if moved == plain:
        raise SystemExit("mutant not caught: srvmissilea one row on")
    print("caught: srvmissilea one row on")


def main():
    """Print the lines or run --mutation-check."""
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
