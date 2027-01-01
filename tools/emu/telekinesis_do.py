# SPDX-License-Identifier: GPL-3.0-or-later
"""Telekinesis's do on a unit (srvdofunc 21, FUN_005c98f0), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python telekinesis_do.py --mutation-check
    uv run python telekinesis_do.py inc > ../../tests/telekinesis_do_cases.inc

The do runs on the loaded Skills.txt row with its knockback roll (FUN_0045c390, Param2 through FUN_004efc20),
physical and element rolls (FUN_0056e170, FUN_0056e0c0) on the caster's seed for real. Hooked: the busy test
(FUN_00535060), the unit's target (FUN_00553540), hostility (FUN_00554200), the rooms and their town test
(FUN_00620bb0, FUN_0061ab00), and the two calls that take the hit record (FUN_0057c6c0, FUN_0057cee0).

A case line is `level seed dead knockback damage low high`: the caster's seed low word (high 666), whether the
target is a corpse, the record's flag 8, its lightning damage in 256ths, and the seed left.
tests/game/test_telekinesis_do.cpp replays them.

Not covered: the do on an object or an item, what takes the record.
"""
# gaps-runs: 0045c390, 004efc20, 0056e0c0, 0056e170, 005c98f0
import random
import struct
import sys

import drlg

DO, TELEKINESIS = 0x5C98F0, 43
CORPSE = 12                                              # the monster mode DD
MUTANTS = ("knockback_at_the_chance", "knockback_after_damage", "corpse_no_rolls")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"telekinesis_do: {what}")


class Game:
    """game.exe with its tables loaded, a caster, a target and the callees hooked."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        need(e.r32(e.r32(0x744304) + 0xBA0) > TELEKINESIS, "tables not loaded")
        self.game, self.caster, self.target = (e.alloc(0x400) for _ in range(3))
        self.records, self.now = [], {}

        def take(e):
            """FUN_0057c6c0(.., target, record): keep the record."""
            self.records.append(struct.unpack("<28I", e.read(e.arg(2), 0x70)))
            return 0

        e.hook(0x535060, lambda e: int(self.now["busy"]), 0)
        e.hook(0x553540, lambda e: self.target, 2)
        e.hook(0x554200, lambda e: int(self.now["hostile"]), 1)
        e.hook(0x620BB0, lambda e: 0x1111 if e.arg(0) == self.caster else 0x2222, 1)
        e.hook(0x61AB00, lambda e: int(self.now["caster_town" if e.arg(0) == 0x1111 else "town"]), 1)
        e.hook(0x57C6C0, take, 3)
        e.hook(0x57CEE0, lambda e: 0, 2)

    def do(self, level, seed, dead=False, **gates):
        """One do: (return, record or None, seed left)."""
        e = self.e
        self.now = {"busy": False, "hostile": True, "town": False, "caster_town": False, **gates}
        self.records = []
        e.mu.mem_write(self.caster, bytes(0x400))
        e.mu.mem_write(self.target, bytes(0x400))
        caster, target = e.view("unit", self.caster), e.view("unit", self.target)
        target.type, target.mode = 1, CORPSE if dead else 1
        caster["class"] = 1                              # a Sorceress
        caster.seed_low, caster.seed_high = seed, 666
        done = e.call(DO, TELEKINESIS, level, ecx=self.game, edx=self.caster, limit=5_000_000)
        need(len(self.records) <= 1, "more than one hit")
        return done, self.records[0] if self.records else None, (caster.seed_low, caster.seed_high)


def cases(game):
    """Every case line: random seeds at a spread of levels, each on a live target and on a corpse, then a seed
    whose knockback roll is exactly the chance."""
    rand = random.Random(21)
    for level in (1, 2, 8, 9, 16, 17, 22, 23, 28, 29, 40, 60):
        for _ in range(12):
            seed = rand.randrange(1, 2**32)
            for dead in (False, True):
                done, record, after = game.do(level, seed, dead)
                need(done == 1 and record is not None, "do 21 refused")
                need(record[0] == 2 and record[1] & 5 == 5 and record[2] == 0, f"record {record[:8]}")
                yield level, seed, int(dead), (record[1] >> 3) & 1, record[7], *after
    edge = next(seed for seed in range(1, 100_000) if ((seed * 0x6AC690C5 + 666) & 0xFFFFFFFF) % 100 == 35)
    _, record, after = game.do(1, edge)
    need(not record[1] & 8, "a roll of 35 knocked back")
    yield 1, edge, 0, 0, record[7], *after


def model(case, mutant=None):
    """The reading: the knockback draw (Param2 35), then the lightning's (EMin 1, EMax 2 and their brackets)."""
    level, seed, dead = case[:3]
    low, high = seed, 666
    drawn = []

    def rand(bound):
        """FUN_0045c390: one step of the seed, its low word in the bound."""
        nonlocal low, high
        product = low * 0x6AC690C5 + high
        low, high = product & 0xFFFFFFFF, product >> 32
        drawn.append(bound)
        return low % bound

    if mutant == "corpse_no_rolls" and dead:
        return 0, low, high
    if mutant == "knockback_after_damage":
        rand(256)
    roll = rand(100)
    if mutant != "knockback_after_damage":
        rand(256)
    return int(roll <= 35 if mutant == "knockback_at_the_chance" else roll < 35), low, high


def main():
    """Check the reading, the gates and the mutants, or print the test's cases."""
    game = Game()
    got = list(cases(game))
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_005c98f0 (srvdofunc 21) on Telekinesis's row; generated by tools/emu/telekinesis_do.py.")
        print("// level, the caster's seed low word, corpse, knockback, lightning in 256ths, seed left (low, high)")
        for case in got:
            print("    { " + ", ".join(f"{value}u" if k in (1, 5, 6) else str(value) for k, value in enumerate(case)) + " },")
        return
    gates = ({"hostile": False}, {"town": True}, {"caster_town": True}, {"busy": True})
    for gate in gates:
        done, record, after = game.do(1, 1234, **gate)
        need(done == 0 and record is None and after == (1234, 666), f"gate {gate}: {done}, {after}")

    def differ(mutant):
        """How many lines the reading gets wrong."""
        return sum((case[3], *case[5:]) != model(case, mutant) for case in got)

    need(differ(None) == 0, f"{differ(None)} lines differ from the reading")
    print(f"ok: {len(got)} Telekinesis dos, {len(gates)} refusals with no roll")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            caught = differ(mutant)
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught})")


if __name__ == "__main__":
    main()
