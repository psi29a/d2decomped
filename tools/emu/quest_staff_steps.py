# SPDX-License-Identifier: GPL-3.0-or-later
"""The Horadric Staff's quest (Quests/a2q2.cpp): game.exe's own functions.

Run: python quest_staff_steps.py gen N SEED > cases.txt
     python quest_staff_steps.py game cases.txt [--exe /path/to/game.exe]
     python quest_staff_steps.py inc 600 1 > ../../tests/quest_staff_steps_cases.inc
     python quest_staff_steps.py --mutation-check
Compare: test_quest_staff_steps CASES.

Case lines (decimal; FLAGS: the quest's 16 flags; ITEMS: bits 1 scroll,
2 shaft, 4 Cube, 8 amulet, 16 staff carried; AM SH CU: the record's counts of
amulets, shafts and Cubes, data +0x24 / +0x18 / +0x20):
    pick FLAGS ITEMS               -> NEWS BLOCK          (FUN_00599590)
    talk NPC FLAGS ITEMS REWARDED  -> COUNT [STRING GREET]...   (FUN_00599910)
    said NPC STRING FLAGS          -> SCROLL_TAKEN REWARDED FLAGS (FUN_005997f0)
    log FLAGS ACT1 SUMMONER ITEMS SHAFT_DROPPED CUBE_DROPPED AM SH CU ALTAR
                                   -> STATE               (FUN_0059e630)
    join FLAGS ITEMS TOMBS_OPEN PLACED AM SH CU -> FLAGS AM SH CU (FUN_0059e850)
    more ITEMS AM SH CU            -> AM SH CU            (FUN_0059e970)
    made AM SH CU                  -> AM SH CU            (FUN_0059e5c0)
    chest OPERATEFN MODE (FLAGS ITEMS)x3 LOW HIGH AM SH CU SHAFT_DROPPED CUBE_DROPPED
                                   -> OPENED PARTS GOLD LOW HIGH AM SH CU SHAFT_DROPPED CUBE_DROPPED
The chests are FUN_00599c10 / 00599cf0 / 00599df0 with their player callbacks
LAB_00599700 / 00599750 / 005997c0, run for real. Hooked: the carried items
(FUN_00558110), the drop (FUN_00559a30: it always succeeds), the gold drop and
the chest's class drop (only counted), the object's mode and place, the packets,
the scroll's removal, and the next quest's start (FUN_0059b660).
"""
# gaps-runs: 0x599590 0x599910 0x5997f0 0x59e630 0x59e850 0x59e970 0x59e5c0 0x599c10 0x599cf0 0x599df0
# gaps-runs: 0x59eb00 0x545850 0x59ac80 0x544160 0x543790 0x5452c0 0x545200 0x5537d0 0x543640
import random

import _quest_world as rig

STAFF, TOMBS, SUN, FLAGS = 9, 0xD, 0xA, 10
INIT = 0x59EB00
CAIN = 244
REWARDED = 0x1C
ITEM_CODES = ("tr1", "msf", "box", "vip", "hst")                  # ITEMS' bits, low first
CHESTS = {40: 0x599C10, 41: 0x599CF0, 39: 0x599DF0}
DATA_AM, DATA_SH, DATA_CU = 0x24, 0x18, 0x20
SHAFT_DROPPED, CUBE_DROPPED = 0x28, 0x29
for code in ("tr1", "box"):
    rig.CODES[code] = int.from_bytes(code.encode().ljust(4), "little")
MUTANTS = {
    "the pick's Cube before the staff": (0x5995BC, b"\x74\x28", b"\xeb\x28"),
    "Cain's read bit": (0x599966, b"\x6a\x01", b"\x6a\x02"),
    "the log's act gate": (0x59E63E, b"\x6a\x07", b"\x6a\x08"),
    "the log's 9 on the Cube's count": (0x59E791, b"\x74\x1d", b"\x75\x1d"),
    "the log's 9 on the shaft's count": (0x59E7AE, b"\x75\x08", b"\x74\x08"),
    "the made staff's amulet": (0x59E5EF, b"\x01\x50\x24", b"\x01\x50\x20"),
    "the join's amulet count": (0x59E8CC, b"\x01\x4f\x24", b"\x01\x4f\x20"),
    "the later player's Cube count": (0x59E9BB, b"\x83\x46\x20\x01", b"\x83\x46\x24\x01"),
}


def word(rng):
    """The quest's flags: mostly a few of the bits the code reads."""
    value = 0
    for bit, chance in ((0, .15), (1, .2), (3, .35), (4, .3), (5, .3), (6, .3), (10, .2), (13, .2), (15, .1)):
        value |= (rng.random() < chance) << bit
    return value


def items(rng):
    """The parts carried: each on its own, the staff rarely."""
    return sum((rng.random() < chance) << bit for bit, chance in enumerate((.3, .35, .35, .35, .12)))


def signed(value):
    """A count's dword as the number it stands for."""
    return value - (value >> 31 << 32)


def gen(count, seed):
    """`count` random cases, the kinds in turn."""
    rng = random.Random(seed)
    flag = lambda chance: int(rng.random() < chance)
    counts = lambda: " ".join(str(rng.choice((0, 0, 1, 1, 2))) for _ in range(3))
    kinds = ("pick", "talk", "said", "log", "log", "log", "join", "more", "made", "chest", "chest", "chest")
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind == "pick":
            yield f"pick {word(rng)} {items(rng)}"
        elif kind == "talk":
            yield f"talk {rng.choice((CAIN, CAIN, CAIN, 148))} {word(rng)} {items(rng)} {flag(.3)}"
        elif kind == "said":
            yield f"said {rng.choice((CAIN, CAIN, CAIN, 148))} {rng.choice((335, 336, 337, 338, 339, 340))} {word(rng)}"
        elif kind == "log":
            yield f"log {word(rng)} {flag(.9)} {flag(.3)} {items(rng)} {flag(.5)} {flag(.5)} {counts()} {flag(.4)}"
        elif kind == "join":
            yield f"join {word(rng) & rng.choice((0xFFFE, 0x7FFE, 0xFFFF))} {items(rng)} {flag(.85)} {flag(.2)} {counts()}"
        elif kind == "more":
            yield f"more {items(rng)} {counts()}"
        elif kind == "made":
            yield f"made {counts()}"
        else:
            players = " ".join(f"{word(rng)} {items(rng)}" for _ in range(3))
            yield (f"chest {rng.choice((39, 40, 41))} {rng.choice((0, 0, 0, 0, 1, 2))} {players} "
                   f"{rng.getrandbits(32)} {rng.getrandbits(32)} {counts()} {flag(.3)} {flag(.3)}")


class Staff(rig.World):
    """The world with a2q2's record and what its functions call out to."""

    def __init__(self, exe=None):
        """Three players, an NPC, a chest, an item and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc, self.chest, self.item, self.out = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100), e.alloc(16)
        self.row = e.alloc(0x200)
        self.drops = []
        e.hook(0x620870, lambda e: 0, 2)                                         # a unit's place
        e.hook(0x640E90, lambda e: self.row, 1)                                  # its objects.txt row: no Mode1
        e.hook(0x559A30, lambda e: self.drops.append(e.r32(self.chest + 0xB8)) or self.item, 5)
        self.logged("mode", 0x624690, 2)
        self.logged("identified", 0x6280D0, 3)
        self.logged("chest", 0x585B90, 0, "EDX")
        self.logged("gold", 0x585970, 2)
        self.logged("line", 0x6612F0, 3)
        self.logged("removed", 0x5440A0, 1)
        self.logged("thanked", 0x545780, 1)
        self.logged("made", 0x59B660, 0)

    def carry(self, player, mask):
        """`player` carries the parts in `mask`."""
        player.items = {code: mask >> bit & 1 for bit, code in enumerate(ITEM_CODES)}

    def start(self):
        """A new record from FUN_0059eb00, with the Tombs' and the Sun's beside it."""
        self.reset()
        self.drops.clear()
        self.record(TOMBS)
        self.record(SUN)
        record, data = self.record(STAFF, INIT)
        for player in self.players:
            player.level, player.party = 40, -1
        self.set_parties()
        return record, data

    def counts(self, data, values=None):
        """The record's amulet, shaft and Cube counts; or set them."""
        if values is not None:
            for offset, value in zip((DATA_AM, DATA_SH, DATA_CU), values, strict=True):
                self.e.w32(data + offset, value)
        return [signed(self.e.r32(data + offset)) for offset in (DATA_AM, DATA_SH, DATA_CU)]


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    f = [int(one) for one in rest]
    record, data = world.start()
    lead = world.players[0]
    event = world.operate(lead, 0, {8: world.npc, 0xC: lead.unit})
    if kind == "pick":
        world.word(lead, FLAGS, f[0])
        world.carry(lead, f[1])
        news = e.call(0x599590, world.out, regs={"esi": lead.unit, "edi": record}, require_return=True) & 0xFF
        return [news, world.byte(world.out)]
    if kind == "talk":
        npc, flags, carried, rewarded = f
        world.word(lead, FLAGS, flags)
        world.carry(lead, carried)
        if rewarded:
            world.enlist(record + REWARDED, lead)
        e.w32(world.npc + 4, npc)
        e.call(0x599910, ecx=record, edx=event, require_return=True)
        said = [line for line in world.log if line[0] == "line"]
        return [len(said)] + [value for _, _, string, greet in said for value in (string, int(greet != 2))]
    if kind == "said":
        npc, string, flags = f
        world.word(lead, FLAGS, flags)
        lead.items = {"tr1": 1}
        e.w32(event + 0x14, npc)
        e.w32(event + 0x18, string)
        e.call(0x5997F0, ecx=record, edx=event, require_return=True)
        return [world.count("removed"), int(world.listed(record + REWARDED, lead)), world.word(lead, FLAGS)]
    if kind == "log":
        flags, act1, summoner, carried, shaft, cube = f[:6]
        world.word(lead, FLAGS, flags)
        world.word(lead, 7, act1)
        world.word(lead, 14, summoner)
        world.carry(lead, carried)
        world.put(data + SHAFT_DROPPED, shaft)
        world.put(data + CUBE_DROPPED, cube)
        world.counts(data, f[6:9])
        world.put(world.records[SUN][1] + 4, f[9])
        e.call(0x59E630, lead.unit, lead.buffer, world.out, ecx=record, edx=lead.unit, require_return=True)
        return [world.byte(world.out)]
    if kind == "join":
        flags, carried, is_open, placed = f[:4]
        world.word(lead, FLAGS, flags)
        world.carry(lead, carried)
        world.put(world.records[TOMBS][0] + 9, is_open)
        world.put(world.records[TOMBS][1] + 0xB, placed)
        world.counts(data, f[4:])
        e.call(0x59E850, ecx=record, edx=event, require_return=True)
        return [world.word(lead, FLAGS)] + world.counts(data)
    if kind == "more":
        world.carry(lead, f[0])
        world.counts(data, f[1:])
        e.call(0x59E970, ecx=record, edx=event, require_return=True)
        return world.counts(data)
    if kind == "made":
        world.counts(data, f)
        e.call(0x59E5C0, ecx=world.game, edx=lead.unit, require_return=True)
        if world.count("made") != 1 or not world.word(lead, FLAGS) >> 11 & 1:
            raise rig.Unexpected("the player's bit 11 or the next quest's start")
        return world.counts(data)
    operate, mode = f[:2]                                                        # chest
    for index, player in enumerate(world.players):
        world.word(player, FLAGS, f[2 + 2 * index])
        world.carry(player, f[3 + 2 * index])
    low, high = f[8:10]
    e.w32(world.quests + 0x18, low)
    e.w32(world.quests + 0x1C, high)
    world.counts(data, f[10:13])
    world.put(data + SHAFT_DROPPED, f[13])
    world.put(data + CUBE_DROPPED, f[14])
    e.w32(world.chest + 0x10, mode)
    event = world.operate(lead, world.chest, {8: lead.unit, 0x10: 354})
    e.call(CHESTS[operate], ecx=event, require_return=True)
    opened = world.count("mode", world.chest, 2)
    if opened and (world.count("chest", 4) != 1 or world.count("identified") != (len(world.drops) if operate == 41 else 0)):
        raise rig.Unexpected("the chest's class drop or the shaft's identify")
    wanted = rig.CODES[{40: "tr1", 41: "msf", 39: "box"}[operate]]
    if any(code != wanted for code in world.drops):
        raise rig.Unexpected(f"the chest's part {world.drops}")
    return ([opened, len(world.drops), world.count("gold", rig.CODES["gld"]), e.r32(world.quests + 0x18), e.r32(world.quests + 0x1C)]
            + world.counts(data) + [world.byte(data + SHAFT_DROPPED), world.byte(data + CUBE_DROPPED)])


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Staff(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_staff_steps.py", gen, answers, MUTANTS)
