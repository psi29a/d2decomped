# SPDX-License-Identifier: GPL-3.0-or-later
"""Khalim's three chests (Quests/a3q2.cpp): game.exe's own functions.

Run: python quest_khalim_chests.py gen N SEED > cases.txt
     python quest_khalim_chests.py game cases.txt [--exe /path/to/game.exe]
     python quest_khalim_chests.py inc 120 1 > ../../tests/quest_khalim_chests_cases.inc
     python quest_khalim_chests.py --mutation-check
Compare: test_quest_khalim_chests CASES.

Case lines (decimal; ITEMS: bit 1 the chest's part carried, 2 Khalim's Will):
    chest OPERATEFN MODE ITEMS ITEMS ITEMS LOW HIGH -> OPENED PARTS GOLD LOW HIGH
OperateFns 57 / 58 / 59 are FUN_005b8860 (the heart), 005b8940 (the eye) and
005b8a20 (the brain), with their player callbacks LAB_005b8810, LAB_005b8770 and LAB_005b87c0
run for real. Hooked: the carried items (FUN_00558110), the part's drop
(FUN_00559a30: it always succeeds), the gold drop and the chest's class drop
(only counted), the object's mode and place.
"""
# gaps-runs: 0x5b8860 0x5b8940 0x5b8a20 0x545850 0x5438b0 0x5537d0 0x543640
import random

import _quest_world as rig

KHALIM = 0x10
CHESTS = {57: (0x5B8860, "qhr"), 58: (0x5B8940, "qey"), 59: (0x5B8A20, "qbr")}
for code in ("qhr", "qey", "qbr", "qf2"):
    rig.CODES[code] = int.from_bytes(code.encode().ljust(4), "little")
MUTANTS = {
    "the heart's Will": (0x5B8824, b"\x68\x71\x66\x32\x20", b"\x68\x71\x66\x31\x20"),
    "the heart's part": (0x5B8812, b"\x68\x71\x68\x72\x20", b"\x68\x71\x65\x79\x20"),
    "the brain's Will": (0x5B87D4, b"\x68\x71\x66\x32\x20", b"\x68\x71\x66\x31\x20"),
    "the brain's part": (0x5B87C2, b"\x68\x71\x62\x72\x20", b"\x68\x71\x65\x79\x20"),
    "the eye's part": (0x5B8772, b"\x68\x71\x65\x79\x20", b"\x68\x71\x68\x72\x20"),
    "the gold's floor": (0x5B8987, b"\x83\xc1\x05", b"\x83\xc1\x04"),
}


def gen(count, seed):
    """`count` random openings."""
    rng = random.Random(seed)
    for _ in range(count):
        items = " ".join(str(rng.choice((0, 0, 0, 1, 2, 3))) for _ in range(3))
        yield f"chest {rng.choice((57, 58, 59))} {rng.choice((0, 0, 0, 0, 1, 2))} {items} {rng.getrandbits(32)} {rng.getrandbits(32)}"


class Khalim(rig.World):
    """The world with a3q2's record and what its chests call out to."""

    def __init__(self, exe=None):
        """Three players, a chest, an item and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.chest, self.item, self.row = e.alloc(0x100), e.alloc(0x100), e.alloc(0x200)
        self.drops = []
        e.hook(0x620870, lambda e: 0, 2)                                         # a unit's place
        e.hook(0x640E90, lambda e: self.row, 1)                                  # its objects.txt row: no Mode1
        e.hook(0x559A30, lambda e: self.drops.append(e.r32(self.chest + 0xB8)) or self.item, 5)
        self.logged("mode", 0x624690, 2)
        self.logged("chest", 0x585B90, 0, "EDX")
        self.logged("gold", 0x585970, 2)


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    operate, mode, *items, low, high = (int(one) for one in rest)
    address, part = CHESTS[operate]
    world.reset()
    world.drops.clear()
    world.record(KHALIM)
    for player, mask in zip(world.players, items, strict=True):
        player.items = {part: mask & 1, "qf2": mask >> 1 & 1}
        player.level, player.party = 75, -1
    world.set_parties()
    e.w32(world.quests + 0x18, low)
    e.w32(world.quests + 0x1C, high)
    e.w32(world.chest + 0x10, mode)
    event = world.operate(world.players[0], world.chest, {8: world.players[0].unit, 0x10: 405})
    e.call(address, ecx=event, require_return=True)
    opened = world.count("mode", world.chest, 2)
    if opened and world.count("chest", 4) != 1:
        raise rig.Unexpected("the chest's class drop")
    if any(code != rig.CODES[part] for code in world.drops):
        raise rig.Unexpected(f"the chest's part {world.drops}")
    return [opened, len(world.drops), world.count("gold", rig.CODES["gld"]), e.r32(world.quests + 0x18), e.r32(world.quests + 0x1C)]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Khalim(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_khalim_chests.py", gen, answers, MUTANTS)
