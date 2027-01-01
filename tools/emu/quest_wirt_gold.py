# SPDX-License-Identifier: GPL-3.0-or-later
"""Wirt's body's gold (FUN_00594630, Quests/a1q4.cpp): game.exe's own body.

Run: python quest_wirt_gold.py gen N SEED > cases.txt
     python quest_wirt_gold.py game cases.txt [--exe /path/to/game.exe]
     python quest_wirt_gold.py inc 100 1 > ../../tests/quest_wirt_gold_cases.inc
     python quest_wirt_gold.py --mutation-check
Compare: test_quest_wirt_gold CASES.

Case lines (decimal; NOFLOOR: the one pile, from 0, that finds no floor, 99 none):
    wirt LOW HIGH NOFLOOR -> PILES LOW HIGH
The body's event is run for as long as it queues itself again, 10 frames on.
FUN_004bc500 draws the count on the quest seed for real. Hooked: the drop
(FUN_00559a30) and the event queue (FUN_005417d0).
"""
# gaps-runs: 0x594630 0x4bc500 0x5438b0
import random

import _quest_world as rig

QUEST_RECORD = 4
MUTANTS = {
    "one pile fewer at least": (0x594658, b"\xba\x0a\x00\x00\x00", b"\xba\x09\x00\x00\x00"),
    "nineteen at most": (0x594651, b"\x6a\x14", b"\x6a\x13"),
    "no floor goes on": (0x59469C, b"\x74\x2a", b"\x90\x90"),
}


def gen(count, seed):
    """`count` random bodies."""
    rng = random.Random(seed)
    for _ in range(count):
        yield f"wirt {rng.getrandbits(32)} {rng.getrandbits(32)} {rng.choice((99, 99, 99, 0, 1, 5, 9, 12, 25))}"


class Wirt(rig.World):
    """The world with the record that keeps the count."""

    def __init__(self, exe=None):
        """One player, the body and the hooks."""
        super().__init__(1, exe)
        e = self.e
        self.body, self.item = e.alloc(0x100), e.alloc(0x100)
        self.piles, self.asked, self.floorless = 0, 0, 99
        e.hook(0x559A30, self.drop, 5)
        self.logged("event", 0x5417D0, 4, "ECX", "EDX")

    def drop(self, e):
        """FUN_00559a30: a pile, unless this one finds no floor."""
        if self.asked == 40:
            raise rig.Unexpected("piles without end")
        found = self.asked != self.floorless
        self.asked += 1
        self.piles += found
        if e.r32(self.body + 0xB8) != rig.CODES["gld"]:
            raise rig.Unexpected("a drop that is not gold")
        return self.item if found else 0


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    _, low, high, floorless = case.split()
    world.reset()
    record, _ = world.record(QUEST_RECORD)
    e.w32(world.quests + 0x18, int(low))
    e.w32(world.quests + 0x1C, int(high))
    e.w32(world.game + 0xA8, 1000)
    world.piles, world.asked, world.floorless = 0, 0, int(floorless)
    frame = 1000
    while True:
        world.log.clear()
        e.call(0x594630, ecx=record, edx=world.body, require_return=True)
        queued = [line for line in world.log if line[0] == "event"]
        if not queued:
            break
        frame += 10
        if len(queued) != 1 or queued[0][2:5] != (world.body, 7, frame):
            raise rig.Unexpected(f"the next pile's event {queued}")
        e.w32(world.game + 0xA8, frame)
    return [world.piles, e.r32(world.quests + 0x18), e.r32(world.quests + 0x1C)]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Wirt(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_wirt_gold.py", gen, answers, MUTANTS)
