#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Tainted Sun, step by step: game.exe 1.14d's own functions
(Quests/a2q3.cpp) against d2d's.

    uv run python quest_sun_steps.py gen 3000 1 > /tmp/cases.txt
    uv run python quest_sun_steps.py game /tmp/cases.txt | tr -d '\\r' > /tmp/game.txt
    build/tests/test_quest_sun_steps /tmp/cases.txt | diff /tmp/game.txt -
    uv run python quest_sun_steps.py inc 600 1 | tr -d '\\r' > ../../tests/quest_sun_steps_cases.inc
    uv run python quest_sun_steps.py --mutation-check

A case line, all numbers; WORD is quest 11's 16 flags (bit n is bit n):

    init                    -> STATE LOG BASE CHAIN WORD_INDEX
    block I                 -> COUNT, then NPC STRING GREET each (block I at 0x73a188)
    join WORD               -> STATE LOG DARK GAME_FLAG
    talk NPC WORD STATE OPEN REWARDED     -> COUNT, then STRING GREET each
    alert NPC WORD STATE    -> SHOWN
    enter FROM INTO STATE OPEN TIMER REWARDED LOW HIGH
                            -> STATE TICKS REWARDED LOW HIGH (TICKS 0: no timer started; the quest seed)
    sky DARK ACT            -> SENT PERIOD DARK (S->C 0x53 to a player in ACT, 0 the first)
    told STATE OPEN WORD WORD WORD -> STATE WORD WORD WORD (the first player hears Drognan's 348)
    dark STATE DARK WORD WORD WORD -> STATE LOG DARK WORD WORD WORD (the darkness's timer, 0x59ed80)
    altar MODE OPEN LOW HIGH then WORD STAFF_DONE AMULET STAFF LEVEL PARTY for each of 3 players (the first uses it)
                            -> USED REFUSED AMULETS GOLD LOW HIGH STATE GAME_FLAG WORD WORD WORD

FUN_0059eea0 (the record's set-up) makes the record every case starts from.
`join` has Act 2 made already. `altar` is FUN_0059a7e0, its players through
FUN_0059a680 (its level), 0x59a040 (the party) and 0x599fe0 (the rest). Hooked
and only checked for being asked: the drops, the chest, the packets.
"""
# gaps-runs: 0x59a7e0 0x59a270 0x59eea0 0x59a1c0 0x59a5d0 0x59ee00 0x59a680 0x59a100 0x59a570 0x59a170
# gaps-runs: 0x59ebe0 0x59ed80 0x59a4f0 0x59a350 0x59edc0 0x4bc500 0x543790 0x545310 0x5537d0 0x540510
import random

import _quest_world as rig

INIT = 0x59EEA0
SUN, NEXT, STAFF_RECORD, FLAGS, STAFF_WORD = 0xA, 0xB, 9, 11, 10
HANDLERS = {0xA0: 0x59A270, 0xAC: 0x59EE00, 0xC8: 0x599FB0, 0xCC: 0x59EBE0, 0xD4: 0x59A5D0, 0xDC: 0x73A188, 0xEC: 0x59A1C0, 0xF0: 0x59A480}
REWARDED = 0x1C
TEMPLE = 61
NPCS = (177, 177, 177, 176, 175, 198, 199, 202, 244, 210, 200, 201, 178, 146)
LEVELS = (40, 40, 41, 44, 45, 44, 45, 61, 1)
PLACES = (TEMPLE, TEMPLE, TEMPLE, 60, 40, 1)
MUTANTS = {
    "the refusal's staff quest": (0x59A835, b"\x6a\x00", b"\x6a\x02"),
    "Drognan's mark": (0x59A549, b"\x6a\x03", b"\x6a\x04"),
    "Drognan told once": (0x59ECD9, b"\x80\x7e\x0c\x01", b"\x80\x7e\x0c\x02"),
    "the darkness once": (0x59ED87, b"\x80\x7f\x02\x00", b"\x80\x7f\x02\x01"),
    "the altar's level": (0x59A6BA, b"\x39\x87\x98\x00\x00\x00", b"\x39\x87\x94\x00\x00\x00"),
    "a closed quest's player": (0x59A6D1, b"\x6a\x0f", b"\x6a\x0c"),
    "a level player's bit 13": (0x59A6E0, b"\x6a\x0d", b"\x6a\x0c"),
    "the party's act": (0x59A08C, b"\x3c\x01", b"\x3c\x00"),
    "the gold's floor": (0x59ABBD, b"\x83\xc1\x05", b"\x83\xc1\x04"),
    "the rest's bit 14": (0x59A012, b"\x6a\x0e", b"\x6a\x0c"),
    "Drognan's balloon": (0x59A256, b"\x80\x7b\x0c\x01", b"\x80\x7b\x0c\x02"),
    "Fara's balloon": (0x59A1F5, b"\x81\xfe\xb0\x00\x00\x00", b"\x81\xfe\xb2\x00\x00\x00"),
    "the talk's state 4": (0x59A31B, b"\x3c\x04", b"\x3c\x03"),
    "a join on bit 4": (0x59A636, b"\xc6\x43\x0c\x03", b"\xc6\x43\x0c\x02"),
    "the Lost City": (0x59EE0E, b"\x83\xfb\x2c", b"\x83\xfb\x29"),
    "out of town at 2": (0x59EE75, b"\x80\x7e\x0c\x02", b"\x80\x7e\x0c\x01"),
    "the sun back": (0x59A1A0, b"\xc7\x45\xf5\x02", b"\xc7\x45\xf5\x03"),
    "the sun out": (0x59A12E, b"\xc7\x45\xed\x05", b"\xc7\x45\xed\x04"),
}


def word(rng):
    """The quest's flags: mostly a few of the bits the code reads."""
    value = 0
    for bit, chance in ((0, .2), (1, .25), (2, .35), (3, .3), (4, .25), (13, .25), (14, .15), (15, .1)):
        value |= (rng.random() < chance) << bit
    return value


def gen(count, seed):
    """The fixed cases once, then `count` random ones."""
    rng = random.Random(seed)
    yield "init"
    yield from (f"block {index}" for index in range(5))
    yield from (f"sky {dark} {act}" for dark in (0, 1) for act in range(5))
    kinds = ("join", "talk", "talk", "alert", "enter", "altar", "altar", "altar", "told", "dark")
    flag = lambda chance: int(rng.random() < chance)
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind == "join":
            yield f"join {word(rng)}"
        elif kind == "talk":
            yield f"talk {rng.choice(NPCS)} {word(rng) & rng.choice((0xFFFD, 0xBFFD, 0xBFFC, 0xFFFF))} {rng.randrange(6)} {flag(.85)} {flag(.2)}"
        elif kind == "alert":
            yield f"alert {rng.choice(NPCS)} {word(rng)} {rng.randrange(6)}"
        elif kind in ("told", "dark"):
            words = " ".join(str(word(rng) & rng.choice((0xFFFC, 0xFFFF))) for _ in range(3))
            yield f"{kind} {rng.choice((0, 1, 1, 1, 2, 3) if kind == 'told' else (0, 0, 0, 1, 3))} {flag(.85 if kind == 'told' else .2)} {words}"
        elif kind == "enter":
            yield (f"enter {rng.choice(LEVELS)} {rng.choice(LEVELS)} {rng.choice((0, 0, 0, 1, 2, 2, 3, 4))} {flag(.85)} {flag(.2)} {flag(.5)} "
                   f"{rng.getrandbits(32)} {rng.getrandbits(32)}")
        else:
            here = flag(.6)                                                      # most with everyone on the level
            players = []
            for index in range(3):
                level = TEMPLE if index == 0 or here else rng.choice(PLACES)
                flags = word(rng) & (0xFFFF if index and not here else rng.choice((0x3FFF, 0x3FFC, 0xFFFF)))
                players.append(f"{flags} {flag(.2)} {flag(.3)} {flag(.2)} {level} {rng.choice((-1, 1, 1, 2))}")
            yield f"altar {flag(.1)} {flag(.85)} {rng.getrandbits(32)} {rng.getrandbits(32)} {' '.join(players)}"


class Sun(rig.World):
    """The world with a2q3's record and what its functions call out to."""

    def __init__(self, exe=None):
        """Three players, an NPC, the altar and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc, self.altar, self.item = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        self.altar_place = rig.Player(self, 100)
        self.altar_place.level = TEMPLE
        self.units[self.altar] = self.altar_place
        self.rooms[self.altar_place.room] = self.altar_place
        e.w32(self.game + 0xC0, 0x7300)                                          # Act 2's own record: it is made
        self.act = 1
        e.hook(0x5531C0, lambda e: self.reg("ECX"), 1)
        e.hook(0x5382B0, lambda e: self.act, 0)
        self.skies = []
        e.hook(0x53C900, lambda e: self.skies.append(e.read(self.reg("EDX"), 10)) or 0, 0)
        self.logged("packet", 0x53D710, 0)
        self.logged("packet", 0x545760, 0)
        self.logged("dark", 0x61C450, 1)
        self.logged("light", 0x61C4D0, 1)
        self.logged("line", 0x6612F0, 3)
        self.logged("mode", 0x624690, 2)
        self.logged("drop", 0x559A30, 5, answer=self.item)
        self.logged("item_flag", 0x6280D0, 3)
        self.logged("chest", 0x585B90, 0, "EDX")
        self.logged("gold", 0x585970, 2)
        self.logged("news", 0x544190, 1, "EDX")
        self.logged("news", 0x545920, 1, "ECX")
        self.logged("timer", 0x543F10, 1, "EDX")

    def start(self):
        """A new record from FUN_0059eea0, with the staff's and a2q4's beside it."""
        self.reset()
        self.skies.clear()
        self.act = 1
        self.record(STAFF_RECORD)
        out = self.record(SUN, INIT)
        self.record(NEXT)
        for player in self.players:
            player.level, player.party = 40, -1
        self.set_parties()
        return out


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    f = [int(one) for one in rest]
    record, data = world.start()
    lead = world.players[0]
    event = world.operate(lead, 0, {8: world.npc, 0xC: lead.unit})
    if kind == "init":
        for offset, address in HANDLERS.items():
            if e.r32(record + offset) != address:
                raise rig.Unexpected(f"record +{offset:#x} is {e.r32(record + offset):#x}")
        return [world.byte(record + 0xC), world.byte(record + 0xB), world.byte(record + 0xD), e.r32(record + 0x10), e.r32(record + 0xE0)]
    if kind == "block":
        return world.talk_block(record, f[0])
    if kind == "join":
        world.word(lead, FLAGS, f[0])
        e.call(0x59A5D0, ecx=record, edx=event, require_return=True)
        if world.count("dark") != world.byte(data + 2):
            raise rig.Unexpected("the act's darkness")
        return [world.byte(record + 0xC), world.byte(record + 0xB), world.byte(data + 2), world.flags_word(world.game_bytes, FLAGS) >> 13 & 1]
    if kind == "talk":
        npc, flags, state, is_open, rewarded = f
        world.word(lead, FLAGS, flags)
        world.put(record + 0xC, state)
        world.put(record + 9, is_open)
        if rewarded:
            world.enlist(record + REWARDED, lead)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x59A270, ecx=record, edx=event, require_return=True)
        said = [line for line in world.log if line[0] == "line"]
        return [len(said)] + [value for _, _, string, greet in said for value in (string, int(greet != 2))]
    if kind == "alert":
        world.word(lead, FLAGS, f[1])
        world.put(record + 0xC, f[2])
        return [e.call(0x59A1C0, lead.unit, lead.buffer, 0, ecx=record, edx=f[0], require_return=True) & 0xFF]
    if kind == "enter":
        came, into, state, is_open, timer, rewarded, low, high = f
        world.put(record + 0xC, state)
        world.put(record + 9, is_open)
        world.put(data + 1, timer)
        if rewarded:
            world.enlist(record + REWARDED, lead)
        e.w32(world.quests + 0x18, low)
        e.w32(world.quests + 0x1C, high)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x59EE00, ecx=record, edx=event, require_return=True)
        started = [line for line in world.log if line[0] == "timer"]
        if started and (started[0][1] != 0x59ED80 or world.byte(data + 1) != 1):
            raise rig.Unexpected(f"the darkness's timer {started}")
        return [world.byte(record + 0xC), started[0][2] if started else 0, int(world.listed(record + REWARDED, lead)), e.r32(world.quests + 0x18), e.r32(world.quests + 0x1C)]
    if kind in ("told", "dark"):
        for player, flags in zip(world.players, f[2:], strict=True):
            world.word(player, FLAGS, flags)
        words = lambda: [world.word(player, FLAGS) for player in world.players]
        world.put(record + 0xC, f[0])
        if kind == "told":
            world.put(record + 9, f[1])
            e.w32(event + 0x14, NPCS[0])
            e.w32(event + 0x18, 348)
            e.call(0x59EBE0, ecx=record, edx=event, require_return=True)
            return [world.byte(record + 0xC)] + words()
        world.put(data + 1, 1)
        world.put(data + 2, f[1])
        e.call(0x59ED80, ecx=world.game, edx=record, require_return=True)
        return [world.byte(record + 0xC), world.byte(record + 0xB), world.byte(data + 2)] + words()
    if kind == "sky":
        world.act = f[1]
        e.call(0x59A100 if f[0] else 0x59A170, 0, ecx=world.game, edx=lead.unit, require_return=True)
        if not world.skies:
            return [0, 0, 0]
        packet = world.skies[0]
        if packet[0] != 0x53 or packet[5:9] != bytes(4):
            raise rig.Unexpected(f"the sky's packet {packet.hex()}")
        return [1, int.from_bytes(packet[1:5], "little"), packet[9]]
    mode, is_open, low, high = f[:4]                                             # altar
    for index, player in enumerate(world.players):
        flags, done, amulet, staff, player.level, player.party = f[4 + 6 * index:10 + 6 * index]
        world.word(player, FLAGS, flags)
        world.word(player, STAFF_WORD, done)
        player.items = {"vip": amulet, "hst": staff}
    world.set_parties()
    world.put(record + 9, is_open)
    e.w32(world.altar + 0x10, mode)
    e.w32(world.quests + 0x18, low)
    e.w32(world.quests + 0x1C, high)
    event = world.operate(lead, world.altar, {8: lead.unit, 0x10: 149})
    e.call(0x59A7E0, ecx=event, require_return=True)
    used, amulets = world.count("mode", world.altar, 1), world.count("drop", 7)
    if used and (world.count("chest", 4) != 1 or world.count("item_flag", world.item, 0x10, 1) != amulets
                 or e.r32(world.records[STAFF_RECORD][1] + 0x24) != amulets
                 or world.count("light") != is_open or world.count("timer", 0x59A700, 10) != is_open):
        raise rig.Unexpected("the altar's chest, amulets, sky or timer")
    return [used, world.count("sound", lead.unit, 0x13), amulets, world.count("gold", rig.CODES["gld"]), e.r32(world.quests + 0x18), e.r32(world.quests + 0x1C),
            world.byte(record + 0xC), world.flags_word(world.game_bytes, FLAGS) >> 13 & 1] + [world.word(player, FLAGS) for player in world.players]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Sun(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_sun_steps.py", gen, answers, MUTANTS)
