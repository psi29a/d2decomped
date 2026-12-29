# SPDX-License-Identifier: GPL-3.0-or-later
"""Impale's price on the weapon in game.exe 1.14d (SKILLS/SkillAma.cpp, FUN_005daa40).

Run: D2_MPQ_DIR=/path/to/d2 uv run python ama_impale_wear.py [--mutation-check] [--inc > ../../tests/ama_impale_wear_cases.inc]

# gaps-runs: FUN_005daa40

FUN_005daa40(game, chance, loss; EBX the weapon, ESI the player), called by Impale's start (FUN_005dab40) with its
calc2 and calc3, runs for real. Hooked: the weapon-type test FUN_00629bb0 (type 45), the throwing test
FUN_006289f0, the durability test FUN_00629930, the stat getter FUN_00625480 (70 quantity, 72 durability), the
stat set FUN_00627260, the client's update FUN_005531c0 / FUN_0053d130, the throw FUN_0056c3f0 and the break
FUN_0055f850. The draw is real: the player's seed (+0x20, +0x24), seed_low x 0x6ac690c5 + seed_high, its low
word % 100 under the chance.

`--inc` prints rows { throwing, quantity, has durability, durability, chance, loss, seed low, seed high, outcome
(0 nothing, 1 worn, 2 broken, 3 one thrown), durability left when worn, seed low after, seed high after }.
"""
import itertools
import random
import sys

import skill_rig

WEAR = 0x5daa40
IS_TYPE, THROWING, HAS_DURABILITY, GET, SET = 0x629bb0, 0x6289f0, 0x629930, 0x625480, 0x627260
CLIENT, SEND, THROW, BREAK = 0x5531c0, 0x53d130, 0x56c3f0, 0x55f850
NOTHING, WORN, BROKEN, THROWN = range(4)
MULTIPLIER = 0x6ac690c5


class World:
    """The made-up caster, row and units, with the function's callees hooked."""
    def __init__(self):
        """Lay out the units and tables and set the hooks."""
        self.rig = rig = skill_rig.Rig({IS_TYPE: ("", 2), THROWING: ("", 1), HAS_DURABILITY: ("", 1), GET: ("", 3),
                                        SET: ("", 4), CLIENT: ("cd", 1), SEND: ("cd", 4), THROW: ("cd", 0),
                                        BREAK: ("cd", 1)})
        e = rig.e
        self.game, self.player, self.weapon = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)

    def run(self, case):
        """(outcome, durability left when worn, seed after) and the calls."""
        is_weapon, throwing, quantity, has, durability, chance, loss, low, high = case
        rig, e = self.rig, self.rig.e
        e.w32(self.player + 0x20, low)
        e.w32(self.player + 0x24, high)
        rig.answers.update({IS_TYPE: is_weapon, THROWING: throwing, HAS_DURABILITY: has,
                            GET: lambda c: {70: quantity, 72: durability}[c[2]]})
        rig.run(WEAR, self.game, chance, loss, regs={"ebx": self.weapon, "esi": self.player})
        outcome, left = NOTHING, 0
        for entry in rig.log:
            if entry[0] == SET:
                skill_rig.check(entry[1:3] == (self.weapon, 72) and entry[4] == 0, f"set {entry}")
                outcome, left = WORN, entry[3]
            elif entry[0] == THROW:
                skill_rig.check(entry[1:] == (self.game, self.player), f"throw {entry}")
                outcome = THROWN
            elif entry[0] == BREAK:
                skill_rig.check(entry[1:] == (self.game, self.player, self.weapon), f"break {entry}")
                outcome = BROKEN
            elif entry[0] == SEND:
                skill_rig.check(entry[2:] == (self.weapon, 1, 72, left, 0), f"send {entry}")
        return outcome, left, (e.r32(self.player + 0x20), e.r32(self.player + 0x24))


def model(case, mutation=None):
    """The reading of the function: what it should return and write for one case."""
    is_weapon, throwing, quantity, has, durability, chance, loss, low, high = case
    seed = (low, high)
    gate = is_weapon and (quantity > 0 if throwing else has)
    if not gate and not (mutation == "draw_without_gate" and is_weapon):
        return NOTHING, 0, seed
    value = low * MULTIPLIER + high
    seed = (value & 0xffffffff, value >> 32)
    rolled = seed[0] % 100
    if not gate or not (rolled <= chance if mutation == "at_most" else rolled < chance):
        return NOTHING, 0, seed
    if throwing:
        return THROWN, 0, seed
    left = durability - loss
    if left > 0 or (mutation == "keep_at_zero" and left == 0):
        return WORN, left, seed
    return BROKEN, 0, seed


def cases():
    """The cases that cover each branch."""
    rng = random.Random(1)
    seeds = [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(6)]
    for is_weapon, throwing, quantity, has, durability, chance, loss, seed in itertools.product(
            (0, 1), (0, 1), (0, 1, 40), (0, 1), (1, 5, 40), (0, 25, 50, 100), (1, 5), seeds):
        yield (is_weapon, throwing, quantity, has, durability, chance, loss, *seed)


def sweep(world, mutation=None):
    """Run every case against the reading; return the count, or the first difference as text."""
    count = 0
    for case in cases():
        got, want = world.run(case), model(case, mutation)
        if got != want:
            return f"{case}: game {got}, model {want}"
        count += 1
    # the chance's edge: the roll itself
    for low, high in ((1, 0), (12345, 678), (0xffffffff, 0xffffffff)):
        rolled = ((low * MULTIPLIER + high) & 0xffffffff) % 100
        for chance in (rolled, rolled + 1):
            case = (1, 0, 0, 1, 40, chance, 1, low, high)
            got, want = world.run(case), model(case, mutation)
            if got != want:
                return f"{case}: game {got}, model {want}"
            count += 1
    return count


def main():
    """Run the checks, print the frozen rows with --inc, or the mutants with --mutation-check."""
    skill_rig.usage("--mutation-check", "--inc")
    world = World()
    if "--inc" in sys.argv:
        print("// Stock game.exe 1.14d, FUN_005daa40; generated by tools/emu/ama_impale_wear.py --inc.")
        print("// { throwing, quantity, has durability, durability, chance, loss, seed low, seed high, outcome, left, low, high }")
        rng = random.Random(2)
        rows = [(throwing, quantity, has, durability, chance, loss)
                for throwing, quantity, has, durability, chance, loss in itertools.product(
                    (0, 1), (0, 2, 40), (0, 1), (1, 5, 40), (25, 50, 100), (1, 5))
                if (quantity if throwing else durability)]
        for throwing, quantity, has, durability, chance, loss in rng.sample(rows, 120):
            low, high = rng.getrandbits(32), rng.getrandbits(32)
            outcome, left, seed = world.run((1, throwing, quantity, has, durability, chance, loss, low, high))
            print(f"{{ {throwing}, {quantity}, {has}, {durability}, {chance}, {loss}, {low:#x}u, {high:#x}u, "
                  f"{outcome}, {left}, {seed[0]:#x}u, {seed[1]:#x}u }},")
        return
    count = sweep(world)
    skill_rig.check(isinstance(count, int), count)
    print(f"ok: {count} FUN_005daa40 wear cases")
    if "--mutation-check" in sys.argv:
        for mutation in ("draw_without_gate", "at_most", "keep_at_zero"):
            caught = sweep(world, mutation)
            skill_rig.check(isinstance(caught, str), f"mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
