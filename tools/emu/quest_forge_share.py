# SPDX-License-Identifier: GPL-3.0-or-later
"""The Hellforge's last blow and what the other players get (Quests/a4q3.cpp):
game.exe's own FUN_005b5c10 with FUN_005b5b00 and LAB_005b5bb0.

Run: python quest_forge_share.py gen N SEED > cases.txt
     python quest_forge_share.py game cases.txt [--exe /path/to/game.exe]
     python quest_forge_share.py inc 200 1 > ../../tests/quest_forge_share_cases.inc
     python quest_forge_share.py --mutation-check
Compare: test_quest_forge_share CASES.

Case lines (decimal; PARTY: the striker's party, -1 none; FLAGS: quest 0x1b's
16 flags; ITEMS: bit 1 the hammer, 2 the soulstone carried; LEVEL: theirs):
    strike PARTY (FLAGS ITEMS LEVEL PARTY)x2
        -> STRIKER_FLAGS (FLAGS HAMMER_TAKEN STONE_TAKEN)x2 SHARES
The third blow lands: the party walk (FUN_00540510), the share, the act lookup
(FUN_006427f0), the item removal (FUN_00544160) and the walk over every player
(FUN_005537d0) run for real. Hooked: the carried items (FUN_00558110), the
removal of the item found (FUN_005440a0), the hammer in hand (FUN_0063bef0,
FUN_006335f0), the striker's flags (FUN_00543520), a player's room, level and
party id, the forge's objects.txt row and mode, the events and packets.
"""
# gaps-runs: 0x5b5c10 0x5b5b00 0x544160 0x6427f0 0x540510 0x5537d0 0x65c3e0 0x543640
import random

import _quest_world as rig

FORGE_RECORD, FLAGS, BLOWS, SHARES = 0x18, 0x1B, 0xC, 0x14
CODES = ("hfh", "mss")
for code in CODES:
    rig.CODES[code] = int.from_bytes(code.encode().ljust(4), "little")
LEVELS = (103, 107, 108, 103, 107, 75, 40, 109)
MUTANTS = {
    "a player already done": (0x5B5B24, b"\x6a\x01", b"\x6a\x02"),
    "another act's player": (0x5B5B4F, b"\x75\x4f", b"\x90\x90"),
    "the soulstone": (0x5B5B5F, b"\x68\x6d\x73\x73\x20", b"\x68\x68\x66\x68\x20"),
    "bit 13": (0x5B5B6D, b"\x6a\x0d", b"\x6a\x0c"),
    "the others' bit 14": (0x5B5BE2, b"\x6a\x0e", b"\x6a\x0c"),
}


def flags(rng):
    """The quest's flags: mostly a few of the bits the code reads."""
    return sum((rng.random() < chance) << bit for bit, chance in
               ((0, .1), (1, .1), (2, .4), (3, .4), (5, .3), (11, .3), (12, .2), (13, .1), (15, .1)))


def gen(count, seed):
    """`count` random strikes."""
    rng = random.Random(seed)
    for _ in range(count):
        others = " ".join(f"{flags(rng)} {rng.randrange(4)} {rng.choice(LEVELS)} {rng.choice((-1, 1, 1, 1, 2))}" for _ in range(2))
        yield f"strike {rng.choice((-1, 1, 1, 1, 1, 2))} {others}"


class Forge(rig.World):
    """The world with the forge's record and what the strike calls out to."""

    def __init__(self, exe=None):
        """Three players, the forge, the hammer and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.forge, self.weapon, self.row, self.code = (e.alloc(0x100) for _ in range(4))
        e.w32(self.row + 0x80, rig.CODES["hfh"])
        self.items_taken = []
        self.looking = 0
        e.hook(0x558110, self.find, 1)
        e.hook(0x5440A0, lambda e: self.items_taken.append((self.looking_unit, self.looking)) or 0, 1)
        e.hook(0x543520, lambda e: self.players[0].buffer, 1)
        e.hook(0x640E90, lambda e: self.row, 1)
        e.hook(0x63BEF0, lambda e: self.weapon, 1)
        e.hook(0x6335F0, lambda e: self.row, 1)
        self.logged("mode", 0x624690, 2)
        self.logged("event", 0x5417D0, 4)
        self.logged("log_line", 0x544350, 2)
        self.logged("log", 0x544300, 3)
        self.logged("news", 0x545920, 1)
        self.logged("packet", 0x545760, 0)

    def find(self, e):
        """FUN_00558110: a stand-in item when the player has one; which code and player were asked."""
        self.looking, self.looking_unit = e.arg(0), self.reg("EDX")
        return self.carried(self.looking_unit, self.looking)


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    _, *rest = case.split()
    f = [int(one) for one in rest]
    world.reset()
    world.items_taken.clear()
    record, data = world.record(FORGE_RECORD)
    e.w32(record + 0xE0, FLAGS)
    e.w32(data + BLOWS, 2)
    lead = world.players[0]
    lead.level, lead.party, lead.items = 107, f[0], {"hfh": 1}
    e.w32(lead.unit + 0x60, 1)
    for index, player in enumerate(world.players[1:]):
        word, items, player.level, player.party = f[1 + 4 * index:5 + 4 * index]
        world.word(player, FLAGS, word)
        player.items = {code: items >> bit & 1 for bit, code in enumerate(CODES)}
    world.set_parties()
    e.w32(world.forge + 0x10, 2)
    e.call(0x5B5C10, ecx=world.operate(lead, world.forge, {8: lead.unit}), require_return=True)
    if world.count("mode", world.forge, 3) != 1 or world.items_taken[0] != (lead.unit, rig.CODES["hfh"]):
        raise rig.Unexpected("the last blow")
    out = [world.word(lead, FLAGS)]
    for player in world.players[1:]:
        out += [world.word(player, FLAGS)] + [world.items_taken.count((player.unit, rig.CODES[code])) for code in CODES]
    return out + [e.r32(data + SHARES)]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Forge(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_forge_share.py", gen, answers, MUTANTS)
