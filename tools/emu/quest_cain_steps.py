#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Search for Cain's join, chain, balloon, stone order, Gibbet and missed
rescue: game.exe 1.14d's own functions (Quests/a1q4.cpp) against d2d's.

    uv run python quest_cain_steps.py gen 3000 1 > /tmp/cases.txt
    uv run python quest_cain_steps.py game /tmp/cases.txt | tr -d '\\r' > /tmp/game.txt
    build/tests/test_quest_cain_steps /tmp/cases.txt | diff /tmp/game.txt -
    uv run python quest_cain_steps.py inc 420 1 | tr -d '\\r' > ../../tests/quest_cain_steps_cases.inc
    uv run python quest_cain_steps.py --mutation-check

A case line, all numbers; WORD is quest 4's 16 flags (bit n is bit n):

    init                          -> STATE LOG BASE CHAIN WORD_INDEX
    block I                       -> COUNT, then NPC STRING GREET each (block I at 0x737668)
    join WORD BKS BKD             -> STATE LOG REJOINED STONES_OPEN DECIPHERED CLOSED CAMP_DUE GAME_FLAG TREE_USED
    chain STATE OPEN              -> STATE PASSED_ON
    alert WORD NPC STATE BKS MISSED THANKED -> SHOWN
    order LOW HIGH                -> the five stones, LOW HIGH after
    gibbet MODE STATE OPEN RESOLVED then WORD LEVEL PARTY for each of 3 players (the first uses it)
                                  -> OPENED LOG WORD WORD WORD
    voice (as gibbet)             -> 1 when the player using it says "impossible" (unit event 0x13)
    closed AKARA DECIPHER STATE WORD WORD WORD -> LOG WORD WORD WORD (the talk with Akara closed: her 97 / the scroll heard in it)
    tristram STATE RESOLVED CAMP WORD WORD WORD -> STATE LOG WORD WORD WORD (the first player goes into Tristram)
    rogues STATE RESOLVED CAMP then WORD PARTY for each of 3 players (the first arrives)
                                  -> STATE LOG RESOLVED CAMP_DUE GAME_FLAG then WORD MISSED each

FUN_005971b0 (the record's set-up) makes the record every case starts from.
`gibbet` runs the operate (FUN_00593480) and, when the cage opens, its mode end
(FUN_00593290), which passes the players through FUN_00593130 and LAB_005931c0;
the party goes through FUN_005930b0. `rogues` is FUN_00597310, its players
through FUN_00592b10. Hooked and only checked for being asked: object modes and
events, Cain's spawn, the packets.
"""
# gaps-runs: 0x597030 0x593480 0x5971b0 0x592fb0 0x592e90 0x597310 0x593d70 0x593130 0x592b10 0x5930b0
# gaps-runs: 0x5921b0 0x592130 0x596de0 0x593290 0x596ca0 0x544300 0x5537d0 0x540510
import random

import _quest_world as rig

INIT = 0x5971B0
CAIN, TOOLS = 4, 3
HANDLERS = {0xA0: 0x592580, 0xA8: 0x5921B0, 0xAC: 0x596DE0, 0xB0: 0x592E20, 0xB8: 0x592E60, 0xC0: 0x593E70, 0xC4: 0x592C80,
            0xC8: 0x592CF0, 0xCC: 0x592250, 0xD4: 0x597030, 0xD8: 0x592B90, 0xDC: 0x737668, 0xEC: 0x592FB0, 0xF0: 0x593D70}
MISSED, THANKED = 0xB4, 0x138
AKARA, CAMP_CAIN = 148, 265
CHAIN_STAND_IN = 0x592D00                                    # hooked: quest 3's +0xf0
LEVELS = (38, 38, 38, 4, 1, 40)
MUTANTS = {
    "a level other than Tristram": (0x593173, b"\x83\xf8\x26", b"\x83\xf8\x04"),
    "the act test of a party member": (0x5930FF, b"\x75\x1d", b"\x90\x90"),
    "a party member's bit 13": (0x593101, b"\x6a\x0d", b"\x6a\x0c"),
    "the Gibbet's state 6": (0x5934B1, b"\x80\x78\x0c\x06", b"\x80\x78\x0c\x05"),
    "the mark at state 2": (0x592177, b"\x6a\x02", b"\x6a\x03"),
    "the mark's bit 3": (0x592190, b"\x6a\x03", b"\x6a\x02"),
    "Tristram's state": (0x596E10, b"\x80\x7f\x0c\x06", b"\x80\x7f\x0c\x07"),
    "the missed bit": (0x592B41, b"\x6a\x0e", b"\x6a\x0c"),
    "the missed list": (0x592B77, b"\x8d\x88\xb4\x00\x00\x00", b"\x8d\x88\x38\x01\x00\x00"),
    "the Rogues' state": (0x5973A5, b"\xba\x07\x00\x00\x00", b"\xba\x06\x00\x00\x00"),
    "a join on bit 4": (0x5970FB, b"\xc6\x47\x0c\x05", b"\xc6\x47\x0c\x04"),
    "a join with the scroll": (0x59719C, b"\xc6\x47\x0c\x04", b"\xc6\x47\x0c\x03"),
    "Akara's balloon at state 1": (0x59301B, b"\x80\xfb\x01", b"\x80\xfb\x02"),
    "Cain's balloon list": (0x593080, b"\x8d\x8b\x38\x01\x00\x00", b"\x8d\x8b\xb4\x00\x00\x00"),
    "the stones' multiplier": (0x592EF2, b"\xb9\xc5\x90\xc6\x6a", b"\xb9\xc7\x90\xc6\x6a"),
    "the chain past state 6": (0x593DB1, b"\x3c\x06", b"\x3c\x05"),
}


def word(rng):
    """Quest 4's flags: mostly a few of the bits the code reads."""
    value = 0
    for bit, chance in ((0, .2), (1, .2), (2, .3), (3, .3), (4, .25), (13, .3), (14, .2), (15, .15)):
        value |= (rng.random() < chance) << bit
    return value


def gen(count, seed):
    """The init and its blocks once, then `count` random cases."""
    rng = random.Random(seed)
    yield "init"
    for index in range(10):
        yield f"block {index}"
    yield f"gibbet 0 5 1 0 0 38 -1 {1 | 1 << 13} 38 1 0 4 1"                      # one done already, their party elsewhere
    kinds = ("join", "chain", "alert", "order", "gibbet", "gibbet", "rogues", "voice", "closed", "tristram")
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind == "join":
            yield f"join {word(rng)} {int(rng.random() < .3)} {int(rng.random() < .3)}"
        elif kind == "chain":
            yield f"chain {rng.choice((0, 0, 1, 5, 6, 6, 7))} {rng.randrange(2)}"
        elif kind == "alert":
            npc = rng.choice((AKARA, AKARA, CAMP_CAIN, CAMP_CAIN, 150))
            yield f"alert {word(rng)} {npc} {rng.randrange(8)} {rng.randrange(2)} {rng.randrange(2)} {rng.randrange(2)}"
        elif kind == "order":
            yield f"order {rng.getrandbits(32)} {rng.getrandbits(32)}"
        elif kind in ("closed", "tristram"):
            words = " ".join(str(word(rng) & rng.choice((0xFFFC, 0xFFF0, 0xFFFF))) for _ in range(3))
            if kind == "closed":
                yield f"closed {int(rng.random() < .6)} {int(rng.random() < .4)} {rng.randrange(1, 7)} {words}"
            else:
                yield f"tristram {rng.choice((5, 6, 6, 6, 7))} {int(rng.random() < .15)} {int(rng.random() < .15)} {words}"
        elif kind in ("gibbet", "voice"):
            players = " ".join(f"{word(rng) if index else word(rng) & rng.choice((0xFFFC, 0xFFFF))} {rng.choice(LEVELS) if index else 38} "
                               f"{rng.choice((-1, 1, 1, 2))}" for index in range(3))
            yield f"{kind} {int(rng.random() < .15)} {rng.choice((0, 3, 5, 5, 5, 6, 7))} {int(rng.random() < .9)} {int(rng.random() < .1)} {players}"
        else:
            players = " ".join(f"{word(rng) & rng.choice((0xFFFC, 0xFFFF))} {rng.choice((-1, 1, 2))}" for _ in range(3))
            yield f"rogues {rng.randrange(8)} {int(rng.random() < .15)} {rng.randrange(2)} {players}"


class Cain(rig.World):
    """The world with quest 4's record and what its functions call out to."""

    def __init__(self, exe=None):
        """Three players, the cage and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.cage, self.cain, self.object_row = e.alloc(0x100), e.alloc(0x100), e.alloc(0x200)
        self.cage_place = rig.Player(self, 100)
        self.units[self.cage] = self.cage_place
        self.rooms[self.cage_place.room] = self.cage_place
        self.cage_place.level = 38
        e.w32(self.object_row + 0xDC, 0x1000)
        e.hook(0x640E90, lambda e: self.object_row, 1)
        e.hook(0x45ADF0, lambda e: 100, 0)
        e.hook(0x45AE20, lambda e: 200, 0)
        self.logged("mode", 0x624690, 2)
        self.logged("event", 0x5417D0, 5)
        self.logged("operated", 0x61AED0, 2)
        self.logged("spawn", 0x5B2F20, 6, answer=self.cain)
        self.logged("remove", 0x543140, 2)
        self.logged("news", 0x544190, 1, "EDX")
        self.logged("news", 0x545920, 1, "ECX")
        self.logged("chain", CHAIN_STAND_IN, 0, answer=1)

    def start(self):
        """A new record from FUN_005971b0, quest 3's after it."""
        self.reset()
        tools, _ = self.record(TOOLS)
        self.e.w32(tools + 0xF0, CHAIN_STAND_IN)
        return self.record(CAIN, INIT)


def players_of(world, fields, with_level):
    """Give the three players their flags, level and party from the case's fields."""
    step = 3 if with_level else 2
    for player, at in zip(world.players, range(0, 3 * step, step)):
        world.word(player, CAIN, fields[at])
        player.level = fields[at + 1] if with_level else 40
        player.party = fields[at + step - 1]
    world.set_parties()


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    fields = [int(one) for one in rest]
    record, data = world.start()
    lead = world.players[0]
    if kind == "init":
        for offset, address in HANDLERS.items():
            if e.r32(record + offset) != address:
                raise rig.Unexpected(f"record +{offset:#x} is {e.r32(record + offset):#x}")
        return [world.byte(record + 0xC), world.byte(record + 0xB), world.byte(record + 0xD), e.r32(record + 0x10), e.r32(record + 0xE0)]
    if kind == "block":
        return world.talk_block(record, fields[0])
    if kind == "join":
        world.word(lead, CAIN, fields[0])
        lead.items = {"bks": fields[1], "bkd": fields[2]}
        e.w32(world.event, world.game)
        e.w32(world.event + 0xC, lead.unit)
        e.call(0x597030, ecx=record, edx=world.event, require_return=True)
        if e.r32(data + 0x7C) != fields[1] + fields[2]:
            raise rig.Unexpected("the scroll count")
        return [world.byte(record + 0xC), world.byte(record + 0xB)] + [world.byte(data + at) for at in (0x4C, 0x4D, 0x4E, 0x63, 0x52)] \
            + [world.flags_word(world.game_bytes, CAIN) >> 13 & 1, e.r32(data + 0x58)]
    if kind == "chain":
        world.put(record + 0xC, fields[0])
        world.put(record + 9, fields[1])
        e.call(0x593D70, ecx=record, require_return=True)
        return [world.byte(record + 0xC), world.count("chain")]
    if kind == "alert":
        world.word(lead, CAIN, fields[0])
        world.put(record + 0xC, fields[2])
        lead.items = {"bks": fields[3]}
        for offset, listed in ((MISSED, fields[4]), (THANKED, fields[5])):
            world.listed(data + offset)
            if listed:
                world.enlist(data + offset, lead)
        return [e.call(0x592FB0, lead.unit, lead.buffer, 0, ecx=record, edx=fields[1], require_return=True) & 0xFF]
    if kind == "order":
        e.w32(world.quests + 0x18, fields[0])
        e.w32(world.quests + 0x1C, fields[1])
        e.call(0x592E90, ecx=record, require_return=True)
        return [e.r16(data + 2 * at) for at in range(5)] + [e.r32(world.quests + 0x18), e.r32(world.quests + 0x1C)]
    if kind in ("closed", "tristram"):
        for player, flags in zip(world.players, fields[3:], strict=True):
            world.word(player, CAIN, flags)
            player.level = 1
        if kind == "closed":
            world.put(data + 0x53, fields[0])
            world.put(data + 0x64, fields[1])
            world.put(record + 0xC, fields[2])
            e.w32(world.cain + 4, AKARA)
            e.call(0x5921B0, ecx=record, edx=world.operate(lead, 0, {8: world.cain, 0xC: lead.unit}), require_return=True)
            return [world.byte(record + 0xB)] + [world.word(player, CAIN) for player in world.players]
        world.put(record + 0xC, fields[0])
        world.put(data + 0x50, fields[1])
        world.put(data + 0x51, fields[2])
        e.call(0x596DE0, ecx=record, edx=world.operate(lead, 0, {0xC: lead.unit, 0x14: 4, 0x18: 38}), require_return=True)
        return [world.byte(record + 0xC), world.byte(record + 0xB)] + [world.word(player, CAIN) for player in world.players]
    if kind in ("gibbet", "voice"):
        mode, state, opened, resolved = fields[:4]
        players_of(world, fields[4:], True)
        world.put(record + 0xC, state)
        world.put(record + 9, opened)
        world.put(data + 0x50, resolved)
        e.w32(world.cage + 0x10, mode)
        event = world.operate(lead, world.cage, {8: lead.unit, 0x10: 26})
        e.call(0x593480, ecx=event, require_return=True)
        used = world.count("mode", world.cage, 1)
        if kind == "voice":
            return [world.count("sound", lead.unit, 0x13)]
        if used:
            if world.count("operated") != 1 or world.count("event") != 2:
                raise rig.Unexpected("the cage's events")
            world.log.clear()
            e.call(0x593290, ecx=world.game, edx=world.cage, require_return=True)
            if world.count("spawn") != 1 or world.count("sound", lead.unit, 0x30) != 1:
                raise rig.Unexpected("Cain's spawn")
        return [used, world.byte(record + 0xB)] + [world.word(player, CAIN) for player in world.players]
    state, resolved, camp = fields[:3]
    players_of(world, fields[3:], False)
    world.put(record + 0xC, state)
    world.put(data + 0x50, resolved)
    world.put(data + 0x51, camp)
    world.listed(data + MISSED)
    e.call(0x597310, ecx=world.game, edx=lead.unit, require_return=True)
    out = [world.byte(record + 0xC), world.byte(record + 0xB), world.byte(data + 0x50), world.byte(data + 0x52),
           world.flags_word(world.game_bytes, CAIN) >> 13 & 1]
    for player in world.players:
        out += [world.word(player, CAIN), int(world.listed(data + MISSED, player))]
    return out


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Cain(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_cain_steps.py", gen, answers, MUTANTS)
