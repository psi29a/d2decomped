# SPDX-License-Identifier: GPL-3.0-or-later
"""The Arcane Sanctuary's "!" and the Summoner's talks: game.exe's own bodies.

Run: python quest_act2_balloons.py gen N SEED > cases.txt
     python quest_act2_balloons.py game cases.txt [--exe /path/to/game.exe]
     python quest_act2_balloons.py inc 300 1 > ../../tests/quest_act2_balloons_cases.inc
     python quest_act2_balloons.py --mutation-check
Compare: test_quest_act2_balloons CASES.

Case lines (decimal; FLAGS: the quest's 16 flags):
    alert NPC FLAGS STATE GUARD GUARDNEW -> ALERT               (FUN_0059aca0, a2q4)
    talk NPC FLAGS STATE OPEN REWARDED   -> COUNT [STRING GREET]...  (FUN_0059bbc0, a2q5)
Each record is made by its own init (FUN_0059f2a0, FUN_0059c280). Hooked: the
line's add (FUN_006612f0).
"""
# gaps-runs: 0x59aca0 0x59bbc0 0x59f2a0 0x59c280 0x5452c0 0x543790
import random

import _quest_world as rig

ARCANE, SUMMONER, ARCANE_FLAGS, SUMMONER_FLAGS = 0xB, 0xC, 12, 13
REWARDED = 0x1C
ALERT_NPCS = (177, 201, 331, 331, 331, 244)
TALK_NPCS = (177, 176, 175, 198, 199, 202, 244, 210, 200, 201, 178, 146)
MUTANTS = {
    "Drognan's state": (0x59AD0C, b"\x80\x7f\x0c\x01", b"\x80\x7f\x0c\x02"),
    "the guard's second line": (0x59ACE9, b"\x6a\x08", b"\x6a\x07"),
    "the guard's state 2": (0x59ACDF, b"\x83\xe8\x02", b"\x83\xe8\x01"),
    "the reward's block": (0x59BC04, b"\x6a\x01", b"\x6a\x02"),
    "the rewarded one's block": (0x59BC2D, b"\x6a\x02", b"\x6a\x01"),
    "a done quest's bit 13": (0x59BC56, b"\x6a\x0d", b"\x6a\x01"),
}


def word(rng):
    """The quest's flags: mostly a few of the bits the code reads."""
    return sum((rng.random() < chance) << bit for bit, chance in ((0, .2), (1, .25), (7, .35), (8, .35), (13, .35), (15, .1)))


def gen(count, seed):
    """`count` random cases, the two kinds in turn."""
    rng = random.Random(seed)
    for number in range(count):
        if number % 2:
            yield f"alert {rng.choice(ALERT_NPCS)} {word(rng)} {rng.randrange(5)} {rng.choice((0, 0, 1, 2, 2))} {int(rng.random() < .5)}"
        else:
            yield f"talk {rng.choice(TALK_NPCS)} {word(rng)} {rng.randrange(4)} {int(rng.random() < .85)} {int(rng.random() < .2)}"


class Balloons(rig.World):
    """The world with the two records."""

    def __init__(self, exe=None):
        """One player, an NPC and the hook."""
        super().__init__(1, exe)
        self.npc = self.e.alloc(0x100)
        self.logged("line", 0x6612F0, 3)


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    f = [int(one) for one in rest]
    world.reset()
    lead = world.players[0]
    if kind == "alert":
        npc, flags, state, guard, new = f
        record, data = world.record(ARCANE, 0x59F2A0)
        world.word(lead, ARCANE_FLAGS, flags)
        world.put(record + 0xC, state)
        world.put(data + 0x40, guard, 2)
        world.put(data + 0x46, new)
        return [e.call(0x59ACA0, lead.unit, lead.buffer, 0, ecx=record, edx=npc, require_return=True) & 0xFF]
    npc, flags, state, is_open, rewarded = f
    record, _ = world.record(SUMMONER, 0x59C280)
    world.word(lead, SUMMONER_FLAGS, flags)
    world.put(record + 0xC, state)
    world.put(record + 9, is_open)
    if rewarded:
        world.enlist(record + REWARDED, lead)
    e.w32(world.npc + 4, npc)
    e.call(0x59BBC0, ecx=record, edx=world.operate(lead, 0, {8: world.npc, 0xC: lead.unit}), require_return=True)
    said = [line for line in world.log if line[0] == "line"]
    return [len(said)] + [value for _, _, string, greet in said for value in (string, int(greet != 2))]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Balloons(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_act2_balloons.py", gen, answers, MUTANTS)
