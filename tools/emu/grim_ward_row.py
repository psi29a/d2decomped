# SPDX-License-Identifier: GPL-3.0-or-later
"""Which corpses Grim Ward takes and which totem it starts (srvdofunc 75, FUN_005d89b0), and which ones Find Potion
and Find Item start on (0x5d80c0, 0x5d8760), by game.exe's own code on its own loaded tables.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python grim_ward_row.py > g.txt
    ../../build/tests/test_grim_ward_row --cases g.txt
    uv run python grim_ward_row.py --mutation-check

game.exe loads every table (drlg.boot: FUN_00619300). For every MonStats row, FUN_005d89b0 runs on a corpse of that
class (a monster in mode 12 with no states) with the loaded Grim Ward row, the corpse test (FUN_00645590 with
FUN_0063a770, FUN_004638a0 and FUN_00621f60) and the MonStats2 lookup (FUN_00451fe0) as in the exe. Then the two
start functions on the same corpse (FUN_006455e0, FUN_00639df0 real).
Hooked (not the claim): the target (FUN_00553540), its spot and room (FUN_0045adf0, FUN_0045ae20, FUN_00620bb0,
FUN_00463740), the free spot (FUN_0064e7b0, always found), the missile make (FUN_0059fa30, its row read), the two
states set on the corpse (FUN_00639db0, read) and the client update (FUN_0064c040).

A line is `<MonStats row> <Missiles row, -1 refused> <states set> <start 33 takes> <start 34 takes>`. The numbers are the game's: print them, don't
commit them.
"""
import sys

import drlg

# gaps-runs: 005d89b0 005d80c0 005d8760 00645590 006455e0 0063a770 004638a0 00621f60 00639df0 00451fe0

DATA_TABLE, GRIM_WARD, DO_GRIM_WARD = 0x744304, 0x5D89B0, 75
RECORD_SIZE = 0x23C
START_FUNCS = (0x5D80C0, 0x5D8760)      # srvstfunc 33 (Find Potion, Grim Ward), 34 (Find Item)


class Game:
    """game.exe with its tables loaded and the callees hooked."""
    def __init__(self):
        """Load the tables and plant the hooks."""
        from unicorn.x86_const import UC_X86_REG_EDX

        self.e = e = drlg.boot()
        table = e.r32(DATA_TABLE)
        skill_table, skills = e.r32(table + 0xB98), e.r32(table + 0xBA0)
        self.monsters = e.r32(table + 0xA80)
        self.skill = next(skill for skill in range(skills)
                          if int.from_bytes(e.read(skill_table + skill * RECORD_SIZE + 0x2E, 2), "little") == DO_GRIM_WARD)
        self.unit, self.corpse = e.alloc(0x200), e.alloc(0x200)
        self.fired, self.states = -1, []

        def make(h):
            """FUN_0059fa30: read the missile row."""
            self.fired = h.s32(h.mu.reg_read(UC_X86_REG_EDX) + 0x10)
            return 1

        def state(h):
            """FUN_00639db0: note the state set."""
            self.states.append(h.arg(1))
            return 0
        e.hook(0x59FA30, make, 0)
        e.hook(0x639DB0, state, 3)
        e.hook(0x64C040, lambda h: 0, 1)
        e.hook(0x553540, lambda h: self.corpse, 2)
        e.hook(0x45ADF0, lambda h: 100, 0)
        e.hook(0x45AE20, lambda h: 100, 0)
        e.hook(0x620BB0, lambda h: 0x1000, 1)
        e.hook(0x463740, lambda h: 0x1000, 1)
        e.hook(0x64E7B0, lambda h: 1, 5)

    def fire(self, monster):
        """The do and both starts on a corpse of `monster`."""
        e = self.e
        e.w32(self.corpse, 1)
        e.w32(self.corpse + 4, monster)
        e.w32(self.corpse + 0x10, 0xC)
        self.fired, self.states = -1, []
        e.call(GRIM_WARD, self.skill, 1, ecx=0x1000, edx=self.unit)
        do = f"{monster} {self.fired} {','.join(map(str, self.states)) or '-'}"
        potion, item = (int(bool(e.call(start, self.skill, 1, ecx=0x1000, edx=self.unit))) for start in START_FUNCS)
        return f"{do} {potion} {item}"

    def lines(self):
        """A line a MonStats row."""
        for monster in range(self.monsters):
            yield self.fire(monster)


def mutation_check():
    """Each mutant changes one loaded value; a run that matches the plain one anyway fails the check."""
    game = Game()
    e = game.e
    plain = list(game.lines())
    if not any(line.split()[1] != "-1" for line in plain):
        raise SystemExit("grim_ward_row: nothing was fired")
    table = e.r32(DATA_TABLE)
    stats2, rows = e.r32(table + 0xA90), e.r32(table + 0xA98)
    for name, mask in (("every MonStats2 bit 8 of byte +5 flipped", 8), ("every bit 4 of byte +5 flipped", 4)):
        for row in range(rows):
            at = stats2 + row * 0x134 + 5
            e.mu.mem_write(at, bytes([e.read(at, 1)[0] ^ mask]))
        if list(game.lines()) == plain:
            raise SystemExit(f"mutant not caught: {name}")
        print(f"caught: {name}")
        for row in range(rows):
            at = stats2 + row * 0x134 + 5
            e.mu.mem_write(at, bytes([e.read(at, 1)[0] ^ mask]))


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
