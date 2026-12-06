# SPDX-License-Identifier: GPL-3.0-or-later
"""A monster's drains on a player (El life / mana / stam, Mana Burn), by game.exe's own code.

    uv run python monster_drain.py [N] [SEED] > ../../tests/monster_drain_cases.inc

Runs the real FUN_0057c6c0 with a monster striker (type 1, no hireling) on a player (type 0) with a record whose
physical (+8), life drain (+0x38), mana drain (+0x3c) and stamina drain (+0x40) are set, the reduce flag on. Run for
real inside it: FUN_0057c1e0 (the table at 0x732980: rows 9..11, the drains, no resistance; the life drain summed into
a monster's total +0x4c), FUN_0057c420 (the striker's heal: FUN_00645270, FUN_006272b0 on stat 6), FUN_0057aa60 /
FUN_0057aaa0 (the mana and stamina off). Hooked as life_apply.py hooks them: the stat getter / setter (a dict), max life,
the unit-kind predicates, the events and the other side effects (stun, cold, poison, burn, the overlay FUN_00621e40).
A line is `physical life mana stamina target_life target_mana target_stamina striker_life striker_max` then
`target_life target_mana target_stamina striker_life` after, all 256ths; the first line names this script.
tests/game/test_monster_drain.cpp checks rules::drain_hit and the record's total against each.
"""
import random
import sys

import life_apply


class Drain(life_apply.Game):
    def __init__(self):
        super().__init__(real=(0x57aa60, 0x57aaa0))
        e = self.e
        striker = e.view("unit", self.attacker)
        striker.type, striker["class"] = 1, 2                                     # a monster (zombie1's class), not a hireling
        e.view("unit", self.target).type = 0                                      # the player
        self.max = {}
        e.hook(0x625d10, lambda e: self.max.get(e.arg(0), 0), 1)
        e.hook(0x6272b0, lambda e: self.stats.__setitem__((e.arg(0), e.arg(1)), self.stats.get((e.arg(0), e.arg(1)), 0) + e.arg(2)) or 0, 4)
        e.stub(0, {0x621e40: 3})

    def run(self, case):
        physical, life, mana, stamina, target_life, target_mana, target_stamina, striker_life, striker_max = case
        e = self.e
        self.stats.clear()
        self.stats.update({(self.target, 6): target_life, (self.target, 7): target_life, (self.target, 8): target_mana,
                           (self.target, 10): target_stamina, (self.attacker, 6): striker_life})
        self.max = {self.target: target_life, self.attacker: striker_max}
        e.mu.mem_write(self.rec, b"\0" * 0x80)
        e.w32(self.rec, 1); e.w32(self.rec + 4, 1)
        for offset, value in ((8, physical), (0x38, life), (0x3c, mana), (0x40, stamina)):
            e.w32(self.rec + offset, value)
        e.call(0x57c6c0, self.target, 1, self.rec, ecx=self.game, edx=self.attacker)
        signed = lambda value: value - (1 << 32) if value >> 31 else value
        return tuple(signed(self.stats.get(key, 0) & 0xFFFFFFFF) for key in
                     ((self.target, 6), (self.target, 8), (self.target, 10), (self.attacker, 6)))


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 20261206)
    game = Drain()
    print("// tools/emu/monster_drain.py: game.exe's FUN_0057c6c0 on a monster's record with drains, a player struck.")
    for _ in range(cases):
        fine = lambda most: rng.choice((0, 0, rng.randrange(1, 256), rng.randrange(1, most << 8)))
        case = (fine(60), fine(40), fine(40), fine(40), rng.randrange(1, 400 << 8), rng.choice((0, rng.randrange(1, 300 << 8))),
                rng.choice((0, rng.randrange(1, 200 << 8))))
        striker_max = rng.randrange(1, 300) << 8
        case += (rng.randrange(1, striker_max + 1), striker_max)
        after = game.run(case)
        print('"' + " ".join(str(value) for value in case + after) + '",')


if __name__ == "__main__":
    main()
