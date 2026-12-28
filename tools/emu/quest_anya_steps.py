#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prison of Ice, step by step: game.exe 1.14d's own functions
(Quests/a5q3.cpp) against d2d's.

    uv run python quest_anya_steps.py gen 3000 1 > /tmp/cases.txt
    uv run python quest_anya_steps.py game /tmp/cases.txt | tr -d '\\r' > /tmp/game.txt
    build/tests/test_quest_anya_steps /tmp/cases.txt | diff /tmp/game.txt -
    uv run python quest_anya_steps.py inc 720 1 | tr -d '\\r' > ../../tests/quest_anya_steps_cases.inc
    uv run python quest_anya_steps.py --mutation-check

A case line, all numbers; WORD is the 16 flags of quest word 0x25 (bit n is
bit n), POTIONS data +0xd8, ANYA +0x84, LEFT +0x88 (Nihlathak out of town):

    init                    -> STATE LOG BASE CHAIN WORD_INDEX ANYA LEFT
    block I                 -> COUNT, then NPC STRING GREET each (block I at 0x734320)
    join WORD POTION        -> STATE LOG POTIONS ANYA LEFT
    chain STATE OPEN        -> STATE PASSED_ON
    talk NPC WORD STATE OPEN POTION POTIONS          -> COUNT, then STRING GREET each
    alert NPC WORD STATE OPEN POTION POTIONS         -> SHOWN
    log WORD STATE LOG OPEN POTION PARTNER           -> the log's state (PARTNER: a party member has a potion)
    said NPC STRING WORD STATE LOG OPEN ANYA POTIONS AGAIN POTION SCROLL
                            -> STATE LOG TOLD HEARD AGAIN POTIONS ANYA LEFT CODE QUALITY HOME WORD
    reward DIFFICULTY CLASS TYPE LEVEL LOW HIGH      -> CODE QUALITY LOW HIGH (Anya's 20136, the quest seed; TYPE is game +0x6a)
    level FROM INTO WORD STATE LOG OPEN ANYA LEFT    -> STATE LOG ANYA LEFT WORD
    told WORD WORD WORD     -> the three words after the first player hears 20116
    crowd FROM INTO STATE LOG WORD WORD WORD         -> the three after the first player's level change
    river OPEN MADE         -> object 558s made, at the marker's spot
    halls LEFT MADE         -> superunique 60s made, at the marker's spot
    home MARKER MADE        -> Anyas made by her marker, within 1

FUN_0058a410 (the record's set-up) makes the record every case starts from.
Hooked and only checked for being asked: the items, objects and monsters
made, the packets. d2d marks only the player who heard or moved where game.exe
marks everyone in the game, and gives Anya's item by difficulty alone, as a
single player game (type 3) does; and a player done with the quest shuts it in
d2d when they go from Harrogath to Nihlathak's levels at state 2, which
0x589e57 skips. `inc` leaves those cases out.
"""
# gaps-runs: 0x589580 0x589b00 0x589d80 0x5891d0 0x58a300 0x58a410 0x589f10 0x58a110 0x58a500 0x589160 0x58a6c0
# gaps-runs: 0x5893e0 0x58a2a0 0x543790 0x544300 0x544350 0x5537d0 0x540510
import random

import _quest_world as rig

INIT = 0x58A410
ANYA, NEXT, TOOLS, FLAGS = 0x21, 0x22, 3, 0x25
HANDLERS = {0xA0: 0x589B00, 0xA8: 0x588F80, 0xAC: 0x589D80, 0xC8: 0x589D20, 0xCC: 0x589580, 0xD4: 0x58A110, 0xD8: 0x58A1E0,
            0xDC: 0x734320, 0xE8: 0x58A300, 0xEC: 0x589F10, 0xF0: 0x589160}
MALAH, HOME, FROZEN = 513, 512, 527
NPCS = (MALAH, MALAH, MALAH, HOME, HOME, FROZEN, 511, 520, 514, 515)
SAID = ((MALAH, 20116), (MALAH, 20127), (MALAH, 20132), (MALAH, 20132), (HOME, 20136), (HOME, 20131), (FROZEN, 20131), (HOME, 20132), (MALAH, 20136))
LEVELS = (109, 110, 111, 112, 113, 114, 121, 122, 123, 124, 120, 118)
CHAIN_STAND_IN = 0x592D00                                    # hooked: quest record 0x22's +0xf0
SPOT = (4200, 5300)
MUTANTS = {
    "Malah's string": (0x5895C4, b"\x66\x3d\x94\x4e", b"\x66\x3d\x9f\x4e"),
    "a potion out already": (0x589634, b"\x39\x87\xd8\x00\x00\x00", b"\x39\x87\xdc\x00\x00\x00"),
    "the scroll's bit": (0x5896EC, b"\x6a\x08", b"\x6a\x07"),
    "the reward's bit": (0x5899B5, b"\x6a\x09", b"\x6a\x0b"),
    "20131's state": (0x589A06, b"\x38\x5f\x0c", b"\x38\x5f\x0b"),
    "the talk's state 6": (0x589CDC, b"\x3c\x05", b"\x3c\x04"),
    "the Frozen River": (0x589DB0, b"\x83\xf8\x72", b"\x83\xf8\x73"),
    "the way out of town": (0x589E16, b"\x83\xfb\x6d", b"\x83\xfb\x6e"),
    "the temple's state": (0x589EE4, b"\xc6\x46\x0c\x06", b"\xc6\x46\x0c\x05"),
    "the log's twelve": (0x58A37C, b"\xc6\x01\x0c", b"\xc6\x01\x0b"),
    "Malah's balloon at state 4": (0x589F74, b"\x3c\x04", b"\x3c\x03"),
    "a join on bit 3": (0x58A189, b"\xc6\x46\x0c\x03", b"\xc6\x46\x0c\x04"),
    "the chain from state 5": (0x589166, b"\x3c\x05", b"\x3c\x06"),
    "frozen Anya's object": (0x58A553, b"\xba\x2e\x02\x00\x00", b"\xba\x2f\x02\x00\x00"),
    "the Halls once": (0x58A6E0, b"\x80\xbf\x92\x00\x00\x00\x00", b"\x80\xbf\x93\x00\x00\x00\x00"),
    "Anya made once": (0x589265, b"\x80\xbf\x91\x00\x00\x00\x00", b"\x80\xbf\x92\x00\x00\x00\x00"),
}


def word(rng):
    """The quest's flags: mostly a few of the bits the code reads."""
    value = 0
    for bit, chance in ((0, .15), (1, .3), (2, .25), (3, .25), (7, .2), (8, .35), (9, .3), (10, .15), (13, .25), (14, .2), (15, .1)):
        value |= (rng.random() < chance) << bit
    return value


def gen(count, seed):
    """The fixed cases once, then `count` random ones."""
    rng = random.Random(seed)
    yield "init"
    yield from (f"block {index}" for index in range(7))
    yield from (f"{kind} {first} {second}" for kind in ("river", "halls", "home") for first in (0, 1) for second in (0, 1))
    kinds = ("join", "chain", "talk", "talk", "alert", "alert", "log", "log", "said", "said", "said", "reward", "level", "level", "level", "told", "crowd")
    flag = lambda chance: int(rng.random() < chance)
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind == "join":
            yield f"join {word(rng)} {flag(.3)}"
        elif kind == "chain":
            yield f"chain {rng.randrange(7)} {flag(.7)}"
        elif kind in ("talk", "alert"):
            yield f"{kind} {rng.choice(NPCS)} {word(rng)} {rng.randrange(7)} {flag(.85)} {flag(.3)} {rng.choice((0, 0, 1))}"
        elif kind == "log":
            yield f"log {word(rng) & rng.choice((0xFFFE, 0xDFFC, 0xDFFC))} {rng.randrange(7)} {rng.randrange(7)} {flag(.85)} {flag(.2)} {flag(.4)}"
        elif kind == "said":
            npc, string = rng.choice(SAID)
            yield f"said {npc} {string} {word(rng)} {rng.randrange(7)} {rng.randrange(7)} {flag(.85)} {rng.randrange(3)} {rng.choice((0, 0, 1))} {flag(.3)} {flag(.3)} {flag(.3)}"
        elif kind == "reward":
            yield f"reward {rng.randrange(3)} {rng.randrange(7)} {rng.choice((3, 3, 1))} {rng.choice((20, 45, 46, 65, 66, 90))} {rng.getrandbits(32)} {rng.getrandbits(32)}"
        elif kind == "level":
            yield f"level {rng.choice((109, 109, 111, 118))} {rng.choice(LEVELS)} {word(rng) & rng.choice((0xFFFC, 0xFFFF))} {rng.randrange(7)} {rng.choice((0, 0, 1, 2, 3))} {flag(.85)} {rng.choice((0, 0, 1, 2))} {flag(.3)}"
        elif kind == "told":
            yield f"told {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
        else:
            yield f"crowd {rng.choice((109, 118))} {rng.choice((113, 114, 121, 110))} {rng.randrange(5)} {rng.randrange(2)} {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"


class Anya(rig.World):
    """The world with a5q3's record and what its functions call out to."""

    def __init__(self, exe=None):
        """Three players, an NPC, a marker and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc, self.marker, self.made = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        self.marker_place = rig.Player(self, 100)
        for unit in (self.marker, self.made):
            self.units[unit] = self.marker_place
        self.rooms[self.marker_place.room] = self.marker_place
        path = e.alloc(0x40)
        e.w32(path + 0xC, SPOT[0])
        e.w32(path + 0x10, SPOT[1])
        e.w32(self.marker, 2)
        e.w32(self.marker + 0xC, 77)
        e.w32(self.marker + 0x2C, path)
        bucket = self.game + 0x1120 + 2 * 0x200 + 4 * 77                         # objects, FUN_00552f60's type 2 buckets
        e.w32(bucket, self.marker)
        self.level_number = 90
        e.hook(0x45ADF0, lambda e: SPOT[0], 0)
        e.hook(0x45AE20, lambda e: SPOT[1], 0)
        e.hook(0x6253B0, lambda e: self.level_number, 3)
        e.hook(0x558200, lambda e: self.level_number, 0)
        e.hook(0x6335F0, lambda e: 0, 1)
        e.hook(0x5531C0, lambda e: 0x7100, 1)
        e.hook(0x659B80, lambda e: 60, 2)
        e.hook(0x58F000, lambda e: 0, 1)
        e.hook(0x620870, lambda e: 0, 2)
        e.hook(0x463740, lambda e: 0, 1)
        self.logged("packet", 0x53D710, 0)
        self.logged("npc", 0x545780, 1)
        self.logged("item", 0x5466B0, 4, answer=self.made)
        self.logged("line", 0x6612F0, 3)
        self.logged("gone", 0x543140, 2, "EDX")
        self.logged("away", 0x5A7E60, 3)
        self.logged("away", 0x5A7C20, 3)
        self.logged("news", 0x544190, 1, "EDX")
        self.logged("news", 0x545920, 1, "ECX")
        self.logged("object", 0x555230, 7, "ECX", "EDX", answer=self.made)
        self.logged("npc_at", 0x5459A0, 4, "EDX", answer=self.made)
        self.logged("superunique", 0x54E600, 4, answer=self.made)
        self.logged("chain", CHAIN_STAND_IN, 0, answer=1)
        tables = e.alloc(0x1000)                                                 # 0x744304's: SuperUniques ids at +0xb58
        e.w32(0x744304, tables)

    def start(self):
        """A new record from FUN_0058a410, with quest 3's and a5q4's beside it."""
        self.reset()
        self.put(self.game + 0x6D, 0)
        self.put(self.game + 0x6A, 3)
        self.record(TOOLS)
        out = self.record(ANYA, INIT)
        after, _ = self.record(NEXT)
        self.e.w32(after + 0xF0, CHAIN_STAND_IN)
        for player in self.players:
            player.party = -1
        self.set_parties()
        return out


def lines(world):
    """The messages FUN_00543790 listed: the count, then string and whether it's a greeting."""
    said = [line for line in world.log if line[0] == "line"]
    return [len(said)] + [value for _, _, string, kind in said for value in (string, int(kind != 2))]


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    f = [int(one) for one in rest]
    record, data = world.start()
    lead = world.players[0]
    event = world.operate(lead, 0, {8: world.npc, 0xC: lead.unit})
    byte = lambda at: world.byte(data + at)
    state = lambda: [world.byte(record + 0xC), world.byte(record + 0xB)]

    def put_state(quest_state, log, is_open):
        """The record's state, log and whether it's open."""
        world.put(record + 0xC, quest_state)
        world.put(record + 0xB, log)
        world.put(record + 9, is_open)

    if kind == "init":
        for offset, address in HANDLERS.items():
            if e.r32(record + offset) != address:
                raise rig.Unexpected(f"record +{offset:#x} is {e.r32(record + offset):#x}")
        return state() + [world.byte(record + 0xD), e.r32(record + 0x10), e.r32(record + 0xE0), e.r32(data + 0x84), e.r32(data + 0x88)]
    if kind == "block":
        return world.talk_block(record, f[0])
    if kind == "join":
        world.word(lead, FLAGS, f[0])
        lead.items = {"ice": f[1]}
        e.call(0x58A110, ecx=record, edx=event, require_return=True)
        return state() + [e.r32(data + 0xD8), e.r32(data + 0x84), e.r32(data + 0x88)]
    if kind == "chain":
        put_state(f[0], 0, f[1])
        e.call(0x589160, ecx=record, require_return=True)
        return [world.byte(record + 0xC), world.count("chain")]
    if kind in ("talk", "alert"):
        npc, flags, quest_state, is_open, potion, potions = f
        world.word(lead, FLAGS, flags)
        put_state(quest_state, 0, is_open)
        lead.items = {"ice": potion}
        e.w32(data + 0xD8, potions)
        if kind == "alert":
            return [e.call(0x589F10, lead.unit, lead.buffer, 0, ecx=record, edx=npc, require_return=True) & 0xFF]
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x589B00, ecx=record, edx=event, require_return=True)
        return lines(world)
    if kind == "log":
        flags, quest_state, log, is_open, potion, partner = f
        world.word(lead, FLAGS, flags)
        put_state(quest_state, log, is_open)
        lead.items = {"ice": potion}
        world.players[1].items = {"ice": partner}
        lead.party = world.players[1].party = 1
        world.set_parties()
        e.w32(event + 0x20, 0xEE)
        e.call(0x58A300, 0, lead.buffer, event + 0x20, ecx=record, edx=lead.unit, require_return=True)
        return [world.byte(event + 0x20)]
    if kind == "said":
        npc, string, flags, quest_state, log, is_open, anya, potions, again, potion, scroll = f
        world.word(lead, FLAGS, flags)
        put_state(quest_state, log, is_open)
        e.w32(data + 0x84, anya)
        e.w32(data + 0xD8, potions)
        world.put(data + 0x102, again)
        lead.items = {"ice": potion, "tr2": scroll}
        world.put(event + 0x14, npc, 2)
        world.put(event + 0x18, string, 2)
        e.w32(lead.unit + 4, 0)
        e.w32(world.quests + 0x18, 1)
        e.w32(world.quests + 0x1C, 0)
        e.call(0x589580, ecx=record, edx=event, require_return=True)
        given = [line for line in world.log if line[0] == "item"]
        code, quality = (given[0][1], given[0][3]) if given else (0, 0)
        return state() + [byte(0xAC), byte(0x101), byte(0x102), e.r32(data + 0xD8), e.r32(data + 0x84), e.r32(data + 0x88), code, quality, byte(0xAD),
                          world.word(lead, FLAGS)]
    if kind == "reward":
        difficulty, character_class, game_type, level, low, high = f
        world.put(world.game + 0x6D, difficulty)
        world.put(world.game + 0x6A, game_type)
        world.level_number = level
        world.word(lead, FLAGS, 2)
        e.w32(lead.unit + 4, character_class)
        e.w32(world.quests + 0x18, low)
        e.w32(world.quests + 0x1C, high)
        world.put(event + 0x14, HOME, 2)
        world.put(event + 0x18, 20136, 2)
        e.call(0x589580, ecx=record, edx=event, require_return=True)
        given = [line for line in world.log if line[0] == "item"]
        if len(given) != 1 or given[0][2] != level:
            raise rig.Unexpected("Anya's item")
        return [given[0][1], given[0][3], e.r32(world.quests + 0x18), e.r32(world.quests + 0x1C)]
    if kind in ("level", "crowd"):
        if kind == "level":
            came, into, flags, quest_state, log, is_open, anya, left = f
            words = [flags]
        else:
            came, into, quest_state, log, *words = f
            is_open, anya, left = 1, 0, 0
        for player, flags in zip(world.players, words):
            world.word(player, FLAGS, flags)
        put_state(quest_state, log, is_open)
        e.w32(data + 0x84, anya)
        e.w32(data + 0x88, left)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x589D80, ecx=record, edx=event, require_return=True)
        if kind == "level":
            return state() + [e.r32(data + 0x84), e.r32(data + 0x88), world.word(lead, FLAGS)]
        return [world.word(player, FLAGS) for player in world.players]
    if kind == "told":
        for player, flags in zip(world.players, f):
            world.word(player, FLAGS, flags)
        put_state(1, 0, 1)
        world.put(event + 0x14, MALAH, 2)
        world.put(event + 0x18, 20116, 2)
        e.call(0x589580, ecx=record, edx=event, require_return=True)
        return [world.word(player, FLAGS) for player in world.players]
    if kind == "river":
        put_state(3, 0, f[0])
        world.put(data + 0xA4, f[1])
        e.call(0x58A500, ecx=world.game, edx=world.marker, require_return=True)
        made = [line for line in world.log if line[0] == "object"]
        if made and (made[0][1:5] != (2, 0x22E, *SPOT) or byte(0xA4) != 1):
            raise rig.Unexpected(f"frozen Anya's object: {made}")
        return [len(made)]
    if kind == "halls":
        e.w32(data + 0x88, f[0])
        world.put(data + 0x92, f[1])
        event = world.operate(lead, 0, {8: world.marker_place.room, 0x14: SPOT[0], 0x18: SPOT[1]})
        e.call(0x58A6C0, ecx=event, require_return=True)
        made = [line for line in world.log if line[0] == "superunique"]
        if made and (made[0][1:4] != (60, *SPOT) or byte(0x92) != 1):
            raise rig.Unexpected(f"Nihlathak: {made}")
        return [len(made)]
    world.put(data + 0xE1, f[0])                                                 # home
    e.w32(data + 0xE4, 77)
    world.put(data + 0x91, f[1])
    put_state(5, 6, 1)
    e.call(0x5891D0, record, regs={"edi": data}, require_return=True)
    made = [line for line in world.log if line[0] == "npc_at"]
    if made and (made[0][1:] != (SPOT[0], SPOT[1], world.marker_place.room, 1, HOME) or world.count("chain") != 1):
        raise rig.Unexpected(f"Anya at home: {made}")
    return [len(made)]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Anya(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


def differs(case, got):
    """The cases d2d answers otherwise: the other players' marks, and an item below the difficulty's level."""
    kind, *rest = case.split()
    fields = [int(one) for one in rest]
    if kind in ("told", "crowd"):
        return [int(one) for one in got.split()][1:] != fields[-2:]
    if kind == "level":
        came, into, flags, quest_state, _, is_open, *_ = fields
        return came == 109 and 121 <= into <= 124 and quest_state == 2 and is_open and flags & 3
    if kind == "reward":
        difficulty, _, game_type, level = fields[:4]
        return game_type != 3 and difficulty > 0 and level <= (45, 65)[difficulty - 1]
    return False


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_anya_steps.py", gen, answers, MUTANTS, differs)
