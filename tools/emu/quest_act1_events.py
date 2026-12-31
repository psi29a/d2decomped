#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""What Act 1's quests do to the record and to three players: game.exe 1.14d's
own functions (Quests/a1q3.cpp .. a1q6.cpp) against d2d's.

    export D2_MPQ_DIR=/path/to/d2
    uv run python quest_act1_events.py gen 4000 1 > /tmp/cases.txt
    uv run python quest_act1_events.py game /tmp/cases.txt | tr -d '\\r' > /tmp/game.txt
    ../../build/tests/test_quest_act1_events /tmp/cases.txt | diff /tmp/game.txt -
    uv run python quest_act1_events.py inc 1100 1 | tr -d '\\r' > ../../tests/quest_act1_events_cases.inc
    uv run python quest_act1_events.py --mutation-check

Each record is made by its own set-up (FUN_00591f70, FUN_00595920,
FUN_00596990) and its functions are called through the pointers that wrote:
the message heard +0xcc (FUN_00591490, FUN_00594960, FUN_00595c60), the level
change +0xac (FUN_00595010, FUN_00596010, LAB_00591810), the join +0xd4 (FUN_00591ed0), the
malus picked up +0xb0 (FUN_00591960). Called by address: the malus stand's
operate (FUN_00591ac0), the imbue (FUN_00591790), the Moldy Tome's operate
(FUN_00594e70, then the tome's message), and FUN_00592580's removal of a
spare deciphered scroll. The player loop (FUN_005537d0), the lists
(FUN_00545200, FUN_00545240, FUN_00545290, FUN_00545310), the quest flags and
the party walk (FUN_00540510) run for real. Hooked: what _quest_world hooks,
clvl (FUN_006253b0), and what only sends, plays, removes or makes something.

A case line, all numbers; W a player's quest word, three players, the first
acts; LOG+NEWS: NEWS 1 when a log was sent with flag 1 (FUN_00544300):

    said3 STATE LOG ACTIVE NPC STRING then HOLD PARTY CLVL W for the first, PARTY CLVL W for the others
        -> STATE LOG GAME13 TAKEN CHAINED W W W
    said5 STATE LOG ACTIVE FIRST DUE NPC STRING W W W -> STATE LOG FIRST DUE TOLD CHAINED NEWS W W W
    said6 STATE LOG ACTIVE PAID LISTS NPC STRING W W W -> STATE LOG PENDING PAID LISTS W W W
    enter5 STATE LOG ACTIVE FROM DEST TOLD W W W -> STATE LOG NEWS TOLD W W W
    enter6 STATE LOG ACTIVE FROM DEST PAID W W W -> STATE LOG NEWS PAID W W W
    enter3 STATE LOG ACTIVE FROM W W W          -> STATE LOG NEWS W W W
    join3 W HOLD                                -> STATE LOG
    stand STATE LOG ACTIVE USED CLVL W W W      -> DROPPED STATE LOG REFUSED SHUT NEWS W W W
    picked STATE LOG W                          -> LOG SAID NEWS W
    imbue W                                     -> W
    tome STATE LOG ACTIVE W W W                 -> STATE LOG NEWS W W W
    scroll STONES BKD                           -> TAKEN

LISTS: bit 0 Cain's news, 1 Akara's, 2 Kashya's. PAID: in the record's +0x1c
list. TOME's object is in its first mode.
"""
# gaps-runs: 0x591f70 0x595920 0x596990 0x591490 0x594960 0x595c60 0x595010 0x596010 0x591ed0 0x591960
# gaps-runs: 0x591ac0 0x591790 0x594e70 0x592580 0x545200 0x545240 0x545290 0x545310 0x5537d0 0x540510
import random

import _quest_world as rig

rig.CODES["hdm"] = int.from_bytes(b"hdm ", "little")
TOOLS, CAIN, TOWER, ANDY = 3, 4, 5, 6
INITS = {TOOLS: 0x591F70, CAIN: 0x5971B0, TOWER: 0x595920, ANDY: 0x596990}
NEXT = {TOOLS: ANDY, TOWER: TOOLS, ANDY: 7}
CHAIN_STAND_IN = 0x592D00                                     # hooked: the next record's +0xf0
CALLBACKS = (0x5912E0, 0x594830, 0x595B20)                    # the log sends' per-player callbacks
MUTANTS = {
    "quest 3 heard: the state that returns it": (0x59158f, b"\x80\x7f\x0c\x04", b"\x80\x7f\x0c\x03"),
    "quest 5 heard: the first success talk's flag": (0x594abb, b"\x80\xbf\x1a\x01\x00\x00\x00", b"\x80\xbf\x1a\x01\x00\x00\x01"),
    "quest 6 heard: the bit for log 13": (0x595d41, b"\x6a\x0d", b"\x6a\x0c"),
    "quest 5 level change: cellar 5's state bound": (0x595093, b"\x3c\x04", b"\x3c\x03"),
    "quest 6 level change: the state the Catacombs raise": (0x596035, b"\x80\x7e\x0c\x03", b"\x80\x7e\x0c\x02"),
    "quest 3 level change: the state given": (0x591831, b"\x80\x7e\x0c\x02", b"\x80\x7e\x0c\x01"),
    "quest 3 join: the bit for state 2": (0x591f37, b"\x6a\x02", b"\x6a\x07"),
    "the stand: the clvl": (0x591b5f, b"\x83\xf8\x08", b"\x83\xf8\x09"),
    "the stand: no marks": (0x591be3, b"\x74\x22", b"\xeb\x22"),
    "the pick-up's bit": (0x591988, b"\x6a\x06", b"\x6a\x07"),
    "the imbue's bit": (0x5917a2, b"\x6a\x00", b"\x6a\x02"),
    "the tome's state test": (0x594ed7, b"\x80\x7f\x0c\x01", b"\x80\x7f\x0c\x00"),
    "the spare scroll's flag": (0x5925ee, b"\x80\x78\x4f\x01", b"\x80\x78\x4f\x00"),
}


def word(rng):
    """A quest's flags: mostly a few of the bits the code reads."""
    value = 0
    for bit, chance in ((0, .2), (1, .2), (2, .15), (3, .1), (6, .1), (13, .3), (14, .15), (15, .1)):
        value |= (rng.random() < chance) << bit
    return value


def words(rng):
    """Three players' flags."""
    return f"{word(rng)} {word(rng)} {word(rng)}"


def gen(count, seed):
    """`count` random cases."""
    rng = random.Random(seed)
    kinds = ("said3", "said3", "said5", "said6", "said6", "enter5", "enter5", "enter6", "enter6",
             "enter3", "join3", "stand", "stand", "picked", "imbue", "tome", "scroll")
    for number in range(count):
        kind = kinds[number % len(kinds)]
        active = int(rng.random() < .8)
        log = rng.choice((0, 0, 1, 1, 2, 3, 4))
        if kind == "said3":
            npc, string = rng.choice(((154, 163), (154, 163), (154, 163), (154, 146), (148, 163), (154, 157)))
            others = " ".join(f"{rng.choice((-1, 1, 1, 2))} {rng.choice((1, 7, 8, 20))} {word(rng)}" for _ in range(2))
            yield (f"said3 {rng.choice((1, 2, 3, 4, 4, 4, 5))} {log} {active} {npc} {string} {int(rng.random() < .8)} "
                   f"{rng.choice((-1, 1, 1))} {rng.choice((1, 8, 20))} {word(rng) & rng.choice((0xFFFE, 0xFFFF))} {others}")
        elif kind == "said5":
            npc, string = rng.choice((150, 154, 265, 155, 148, 147, 146)), rng.choice((140, 141, 142, 143, 144, 145, 139, 146))
            yield f"said5 {rng.choice((0, 2, 3, 5, 5))} {log} {active} {int(rng.random() < .6)} {int(rng.random() < .5)} {npc} {string} {words(rng)}"
        elif kind == "said6":
            npc, string = rng.choice(((265, 166), (265, 184), (148, 179), (150, 181), (155, 183), (155, 183), (148, 166), (155, 184)))
            yield f"said6 {rng.randrange(6)} {log} {active} {int(rng.random() < .3)} {rng.getrandbits(3)} {npc} {string} {words(rng)}"
        elif kind in ("enter5", "enter6"):
            town, inside = 1, ((20, 25, 25, 6, 2, 40) if kind == "enter5" else (34, 35, 36, 37, 37, 40, 2))
            source = rng.choice((town, town, 6, 33))
            state = rng.choice((0, 1, 2, 2, 3, 4, 5))
            yield f"{kind} {state} {log} {active} {source} {rng.choice(inside)} {int(rng.random() < .5)} {words(rng)}"
        elif kind == "enter3":
            yield f"enter3 {rng.choice((0, 1, 2, 2, 2, 3, 4))} {log} {active} {rng.choice((1, 1, 6))} {words(rng)}"
        elif kind == "join3":
            yield f"join3 {word(rng) & 0x7FFE} {int(rng.random() < .5)}"
        elif kind == "stand":
            state = rng.choice((0, 1, 2, 3, 4))
            yield f"stand {state} {log} {active} {int(rng.random() < .2)} {rng.choice((1, 7, 8, 9, 30))} {words(rng)}"
        elif kind == "picked":
            yield f"picked {rng.randrange(6)} {log} {word(rng)}"
        elif kind == "imbue":
            yield f"imbue {word(rng)}"
        elif kind == "tome":
            yield f"tome {rng.choice((0, 0, 1, 2, 3, 5))} {rng.choice((0, 0, 1, 3, 4))} {active} {words(rng)}"
        else:
            yield f"scroll {int(rng.random() < .6)} {int(rng.random() < .7)}"


class Acts(rig.World):
    """The world with one act 1 record and what its functions call out to."""

    def __init__(self, exe=None):
        """Three players, an NPC, an object and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc, self.object, self.object_row = e.alloc(0x100), e.alloc(0x100), e.alloc(0x200)
        for player in self.players:
            player.clvl = 1
        e.hook(0x6253B0, lambda e: self.units[e.arg(0)].clvl, 3)
        e.hook(0x640E90, lambda e: self.object_row, 1)
        e.hook(0x5531C0, lambda e: self.reg("ECX"), 1)
        self.logged("chain", CHAIN_STAND_IN, 0, answer=1)
        for callback in CALLBACKS:
            self.logged("news", callback, 1)
        self.logged("close", 0x545780, 1)
        self.logged("credit", 0x5455B0, 0)
        self.logged("removed", 0x544160, 1)
        self.logged("mode", 0x624690, 2, "ECX")
        self.logged("event", 0x5417D0, 4)
        self.logged("drop", 0x559A30, 5, answer=0x7000)
        self.logged("message", 0x5456A0, 1)

    def start(self, quest):
        """A new record from its own set-up, the next record's chain hooked."""
        self.reset()
        following = NEXT.get(quest)
        if following:
            stand_in, _ = self.record(following)
            self.e.w32(stand_in + 0xF0, CHAIN_STAND_IN)
        return self.record(quest, INITS[quest])

    def heard(self, npc, string):
        """The message hook's arguments: the game, the NPC, the player and what was said."""
        e = self.e
        e.w32(self.npc + 4, npc)
        fields = {8: self.npc, 0xC: self.players[0].unit, 0x14: npc, 0x18: string}
        return self.operate(self.players[0], 0, fields)

    def moved(self, source, dest):
        """The level change hook's arguments."""
        self.players[0].level = dest
        return self.operate(self.players[0], 0, {0xC: self.players[0].unit, 0x14: source, 0x18: dest})

    def paid(self, record, value=None):
        """Whether the first player is in the record's +0x1c list; or set it."""
        if value is None:
            return int(self.listed(record + 0x1C, self.players[0]))
        self.listed(record + 0x1C)
        if value:
            self.enlist(record + 0x1C, self.players[0])

    def tower_list(self, base, value=None):
        """Whether the first player is in one of quest 5's lists (12 ids, then the count); or set it."""
        guid = self.players[0].guid
        if value is None:
            count = self.e.r16(base + 0x30)
            return int(any(self.e.r32(base + 4 * at) == guid for at in range(count)))
        self.e.w32(base, guid)
        self.put(base + 0x30, value, 2)

    def flags(self, quest, values):
        """Set the three players' flags of `quest`."""
        for player, value in zip(self.players, values, strict=True):
            self.word(player, quest, value)

    def all_flags(self, quest):
        """The three players' flags of `quest`."""
        return [self.word(player, quest) for player in self.players]


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    fields = [int(one) for one in rest]
    lead = world.players[0]
    quest = {"enter3": TOOLS, "said3": TOOLS, "join3": TOOLS, "stand": TOOLS, "picked": TOOLS, "imbue": TOOLS, "said5": TOWER,
             "enter5": TOWER, "tome": TOWER, "said6": ANDY, "enter6": ANDY, "scroll": CAIN}[kind]
    record, data = world.start(quest)
    for player in world.players:
        player.level, player.party, player.clvl = 1, -1, 1

    def put(offset, value):
        """A byte of the record."""
        world.put(record + offset, value)

    def got(offset):
        """A byte of the record."""
        return world.byte(record + offset)

    def call(offset, args):
        """The record's function at `offset`."""
        e.call(e.r32(record + offset), ecx=record, edx=args, require_return=True)

    news = lambda: int(world.count("news") > 0)
    if kind == "said3":
        state, log, active, npc, string, hold, party, clvl, flags, party1, clvl1, flags1, party2, clvl2, flags2 = fields
        put(0xC, state); put(0xB, log); put(9, active)
        for player, group, level, value in zip(world.players, (party, party1, party2), (clvl, clvl1, clvl2), (flags, flags1, flags2)):
            player.party, player.clvl = group, level
            world.word(player, TOOLS, value)
        world.set_parties()
        lead.items = {"hdm": hold}
        call(0xCC, world.heard(npc, string))
        return [got(0xC), got(0xB), world.flags_word(world.game_bytes, TOOLS) >> 13 & 1, world.count("removed"),
                world.count("chain"), *world.all_flags(TOOLS)]
    if kind == "said5":
        state, log, active, first, due, npc, string, *values = fields
        put(0xC, state); put(0xB, log); put(9, active)
        world.put(data + 0x11A, first)
        world.tower_list(data + 0x34, due)
        world.flags(TOWER, values)
        call(0xCC, world.heard(npc, string))
        return [got(0xC), got(0xB), world.byte(data + 0x11A), world.tower_list(data + 0x34), world.tower_list(data),
                world.count("chain"), news(), *world.all_flags(TOWER)]
    if kind == "said6":
        state, log, active, paid, mask, npc, string, *values = fields
        put(0xC, state); put(0xB, log); put(9, active)
        world.paid(record, paid)
        for index, offset in enumerate((0, 0x84, 0x108)):
            world.listed(data + offset)
            if mask >> index & 1:
                world.enlist(data + offset, lead)
        world.flags(ANDY, values)
        call(0xCC, world.heard(npc, string))
        after = sum(int(world.listed(data + offset, lead)) << index for index, offset in enumerate((0, 0x84, 0x108)))
        return [got(0xC), got(0xB), world.byte(data + 0x195), world.paid(record), after, *world.all_flags(ANDY)]
    if kind in ("enter5", "enter6"):
        state, log, active, source, dest, listed, *values = fields
        put(0xC, state); put(0xB, log); put(9, active)
        if quest == TOWER:
            world.tower_list(data, listed)
        else:
            world.paid(record, listed)
        world.flags(quest, values)
        call(0xAC, world.moved(source, dest))
        kept = world.tower_list(data) if quest == TOWER else world.paid(record)
        return [got(0xC), got(0xB), news(), kept, *world.all_flags(quest)]
    if kind == "enter3":
        state, log, active, source, *values = fields
        put(0xC, state); put(0xB, log); put(9, active)
        world.flags(TOOLS, values)
        call(0xAC, world.moved(source, 2))
        return [got(0xC), got(0xB), news(), *world.all_flags(TOOLS)]
    if kind == "join3":
        flags, hold = fields
        world.word(lead, TOOLS, flags)
        lead.items = {"hdm": hold}
        call(0xD4, world.operate(lead, 0, {0xC: lead.unit}))
        return [got(0xC), got(0xB)]
    if kind == "stand":
        state, log, active, used, clvl, *values = fields
        put(0xC, state); put(0xB, log); put(9, active)
        lead.clvl = clvl
        world.flags(TOOLS, values)
        e.mu.mem_write(world.object, bytes(0x100))
        e.w32(world.object + 0x10, used * 2)
        e.call(0x591AC0, ecx=world.operate(lead, world.object, {8: lead.unit}), require_return=True)
        shut = int(any(line[0] == "mode" and line[-1] == 2 for line in world.log))
        return [world.count("drop"), got(0xC), got(0xB), int(world.count("sound") > 0), shut, news(), *world.all_flags(TOOLS)]
    if kind == "picked":
        state, log, flags = fields
        put(0xC, state); put(0xB, log)
        world.word(lead, TOOLS, flags)
        call(0xB0, world.operate(lead, 0, {0xC: lead.unit}))
        return [got(0xB), world.count("sound"), news(), world.word(lead, TOOLS)]
    if kind == "imbue":
        world.word(lead, TOOLS, fields[0])
        e.call(0x591790, ecx=world.game, edx=lead.unit, require_return=True)
        return [world.word(lead, TOOLS)]
    if kind == "tome":
        state, log, active, *values = fields
        put(0xC, state); put(0xB, log); put(9, active)
        world.flags(TOWER, values)
        e.mu.mem_write(world.object, bytes(0x100))
        event = world.operate(lead, world.object, {8: lead.unit, 0x10: 8})
        e.call(0x594E70, ecx=event, require_return=True)
        if active:                                             # the message is shown with the record open
            call(0xCC, world.heard(0, 127))
        return [got(0xC), got(0xB), news(), *world.all_flags(TOWER)]
    stones, bkd = fields
    world.put(data + 0x4F, stones)
    lead.items = {"bkd": bkd}
    call(0xA0, world.operate(lead, 0, {0xC: lead.unit}))
    return [world.count("removed")]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case."""
    world = Acts(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_act1_events.py", gen, answers, MUTANTS)
