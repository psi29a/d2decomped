#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Act 1's quest talk, balloons, log and chain: game.exe 1.14d's own functions
(Quests/a1q3.cpp .. a1q6.cpp) against d2d's.

    export D2_MPQ_DIR=/path/to/d2
    uv run python quest_act1_talk.py gen 3000 1 > /tmp/cases.txt
    uv run python quest_act1_talk.py game /tmp/cases.txt | tr -d '\\r' > /tmp/game.txt
    ../../build/tests/test_quest_act1_talk /tmp/cases.txt | diff /tmp/game.txt -
    uv run python quest_act1_talk.py inc 900 1 | tr -d '\\r' > ../../tests/quest_act1_talk_cases.inc
    uv run python quest_act1_talk.py --mutation-check

Each record is made by its own set-up (FUN_00591f70, FUN_005971b0,
FUN_00595920, FUN_00596990) and its functions are called through the
pointers that wrote: talk +0xa0 (FUN_005916a0, FUN_00592580, FUN_00594c50,
FUN_00595e20, with FUN_00543790 reading the record's blocks), balloon +0xec
(FUN_00591c30, FUN_005952c0, FUN_005967f0), quest 3's log +0xe8
(FUN_00591d30, FUN_00591cd0, LAB_00591ca0) and chain +0xf0 (FUN_00591e40,
FUN_00595240). Hooked: the message added to the NPC's list (FUN_006612f0),
the player's data, clvl (FUN_006253b0), carried items (FUN_00558110), party
id, and the next record's +0xf0 in the chain.

A case line, all numbers; Q is the quest word (3 .. 6), WORD its 16 flags:

    init Q                                   -> STATE LOG
    block Q I                                -> COUNT, then NPC STRING GREET each
    talk Q STATE ACTIVE NPC WORD LISTS ITEMS CLVL   -> COUNT, then STRING GREET each
    balloon Q STATE ACTIVE NPC WORD LISTS ITEMS CLVL -> SHOWN
    log STATE ACTIVE LOG WORD HOLD MATE CLVL GAME13  -> the log state sent
    chain Q STATE ACTIVE                     -> STATE PASSED_ON

LISTS: quest 4 bit 0 missed, 1 thanked, 2 rewarded; quest 5 bit 0 told, 1
due; quest 6 bit 0 Cain's, 1 Akara's, 2 Kashya's news, 3 rewarded. ITEMS:
bit 0 the malus (quest 3) or the Bark Scroll (quest 4). NPC -1: none.
"""
# gaps-runs: 0x591f70 0x5971b0 0x595920 0x596990 0x5916a0 0x592580 0x594c50 0x595e20 0x543790
# gaps-runs: 0x591c30 0x5952c0 0x5967f0 0x591d30 0x591cd0 0x591e40 0x595240 0x545200 0x545290 0x5452c0
import random

import _quest_world as rig

rig.CODES["hdm"] = int.from_bytes(b"hdm ", "little")
INITS = {3: 0x591F70, 4: 0x5971B0, 5: 0x595920, 6: 0x596990}
CHAIN_STAND_IN = 0x592D00                                       # hooked: the next record's +0xf0
NPCS = {3: (154, 148, 150, 265, 147, 155, 146, 175),
        4: (148, 150, 154, 147, 155, 265, 146, 175),
        5: (265, 154, 148, 155, 150, 147, 146, 175),
        6: (265, 148, 150, 154, 147, 155, 146, 175)}
MUTANTS = {
    "quest 3 talk: the clvl for the malus": (0x59171d, b"\x83\xf8\x08", b"\x83\xf8\x09"),
    "quest 4 talk: the table's last state": (0x592824, b"\x3c\x06", b"\x3c\x05"),
    "quest 5 talk: the table's last block": (0x594d91, b"\x83\xf8\x05", b"\x83\xf8\x02"),
    "quest 6 talk: the state that needs bit 13": (0x595fca, b"\x3c\x04", b"\x3c\x05"),
    "quest 3 balloon: the clvl": (0x591c7a, b"\x83\xf8\x08", b"\x83\xf8\x09"),
    "quest 5 balloon: Gheed's id": (0x595302, b"\x81\xfa\x93\x00\x00\x00", b"\x81\xfa\x94\x00\x00\x00"),
    "quest 6 balloon: the state Cain offers it": (0x596830, b"\x80\x7f\x0c\x01", b"\x80\x7f\x0c\x02"),
    "quest 3 log: the returned state": (0x591de9, b"\x80\x7b\x0c\x05", b"\x80\x7b\x0c\x04"),
    "quest 3 log: the clvl": (0x591e24, b"\x83\xf8\x08", b"\x83\xf8\x09"),
    "quest 3 chain: the state passed on": (0x591e68, b"\x3c\x05", b"\x3c\x04"),
    "quest 5 chain: the state passed on": (0x595254, b"\x3c\x05", b"\x3c\x04"),
}


def word(rng):
    """A quest's flags: mostly a few of the bits the code reads."""
    value = 0
    for bit, chance in ((0, .2), (1, .2), (2, .1), (3, .1), (13, .3), (14, .2), (15, .1)):
        value |= (rng.random() < chance) << bit
    return value


def gen(count, seed):
    """The set-ups and their blocks once, then `count` random cases."""
    rng = random.Random(seed)
    for quest in INITS:
        yield f"init {quest}"
        for index in range(10 if quest == 4 else 4 if quest == 5 else 5):
            yield f"block {quest} {index}"
    kinds = ("talk", "talk", "talk", "balloon", "balloon", "log", "chain")
    for number in range(count):
        kind = kinds[number % len(kinds)]
        active = int(rng.random() < .85)
        if kind == "log":
            flags = word(rng) & rng.choice((0, 0xFFFF))         # half with no bit: the record's own state shows
            yield (f"log {rng.choice((0, 1, 2, 3, 4, 5, 5, 5))} {active} {rng.randrange(7)} {flags} {int(rng.random() < .25)} "
                   f"{int(rng.random() < .25)} {rng.choice((1, 7, 8, 8, 20))} {int(rng.random() < .5)}")
        elif kind == "chain":
            yield f"chain {rng.choice((3, 5))} {rng.choice((0, 0, 1, 2, 3, 4, 5, 5))} {active}"
        else:
            quest = rng.choice((3, 4, 5, 6) if kind == "talk" else (3, 5, 6))
            state = rng.randrange(8 if quest == 4 else 6)
            lists = rng.getrandbits(4) & rng.getrandbits(4)
            lists &= {3: 0, 4: 7, 5: 3, 6: 15}[quest]
            yield (f"{kind} {quest} {state} {active} {rng.choice(NPCS[quest] + (-1,))} {word(rng)} {lists} "
                   f"{int(rng.random() < .35)} {rng.choice((1, 7, 8, 30))}")


class Acts(rig.World):
    """The world with one act 1 record and what its functions call out to."""

    def __init__(self, exe=None):
        """Three players, the NPC and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc = e.alloc(0x100)
        self.lines = []
        for player in self.players:
            player.clvl = 1
        e.hook(0x6253B0, lambda e: self.units[e.arg(0)].clvl, 3)
        e.hook(0x6612F0, lambda e: self.lines.append((e.arg(1) & 0xFFFF, int(e.arg(2) != 2))) or 0, 3)
        self.logged("chain", CHAIN_STAND_IN, 0, answer=1)

    def start(self, quest):
        """A new record from its own set-up, the next record's chain hooked."""
        self.reset()
        self.lines.clear()
        following = {3: 6, 4: 3, 5: 3, 6: 7}[quest]
        stand_in, _ = self.record(following)
        self.e.w32(stand_in + 0xF0, CHAIN_STAND_IN)
        return self.record(quest, INITS[quest])

    def args(self, npc):
        """The talk hook's arguments: the game, the NPC and the first player."""
        e = self.e
        e.mu.mem_write(self.event, bytes(0x40))
        e.w32(self.event, self.game)
        if npc >= 0:
            e.w32(self.npc + 4, npc)
            e.w32(self.event + 8, self.npc)
        e.w32(self.event + 0xC, self.players[0].unit)
        return self.event

    def lists(self, quest, record, data, mask):
        """Put the first player in the record's lists that `mask` names."""
        lead = self.players[0]
        if quest == 5:                                          # 12-entry lists, their counts after them
            for index, base in enumerate((data, data + 0x34)):
                if mask >> index & 1:
                    self.e.w32(base, lead.guid)
                    self.put(base + 0x30, 1, 2)
            return
        places = {4: (data + 0xB4, data + 0x138, record + 0x1C), 6: (data, data + 0x84, data + 0x108, record + 0x1C)}
        for index, address in enumerate(places.get(quest, ())):
            self.listed(address)
            if mask >> index & 1:
                self.enlist(address, lead)


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    fields = [int(one) for one in rest]
    lead = world.players[0]
    quest = 3 if kind == "log" else fields[0]
    record, data = world.start(quest)
    if kind == "init":
        return [world.byte(record + 0xC), world.byte(record + 0xB)]
    if kind == "block":
        return world.talk_block(record, fields[1])
    if kind == "log":
        state, active, log, flags, hold, mate, clvl, game13 = fields
        world.put(record + 0xC, state)
        world.put(record + 9, active)
        world.put(record + 0xB, log)
        world.word(lead, 3, flags)
        lead.clvl, lead.items = clvl, {"hdm": hold}
        world.players[1].items = {"hdm": mate}
        lead.party = world.players[1].party = 1
        world.players[2].party = -1
        world.set_parties()
        world.flags_word(world.game_bytes, 3, game13 << 13)
        out = e.alloc(4)
        sent = e.call(e.r32(record + 0xE8), world.game_buffer, lead.buffer, out, ecx=record, edx=lead.unit, require_return=True)
        if sent & 0xFF != 1:
            raise rig.Unexpected("quest 3's log not answered")
        return [world.byte(out)]
    if kind == "chain":
        _, state, active = fields
        world.put(record + 0xC, state)
        world.put(record + 9, active)
        e.call(e.r32(record + 0xF0), ecx=record, require_return=True)
        return [world.byte(record + 0xC), world.count("chain")]
    _, state, active, npc, flags, mask, items, clvl = fields
    world.put(record + 0xC, state)
    world.put(record + 9, active)
    world.word(lead, quest, flags)
    world.lists(quest, record, data, mask)
    lead.clvl, lead.items = clvl, {"hdm": items} if quest == 3 else {"bks": items}
    if kind == "talk":
        e.call(e.r32(record + 0xA0), ecx=record, edx=world.args(npc), require_return=True)
        return [len(world.lines), *(value for line in world.lines for value in line)]
    return [e.call(e.r32(record + 0xEC), lead.unit, lead.buffer, 0, ecx=record, edx=npc & 0xFFFFFFFF, require_return=True) & 0xFF]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case."""
    world = Acts(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_act1_talk.py", gen, answers, MUTANTS)
