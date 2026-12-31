#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Seven Tombs, step by step: game.exe 1.14d's own functions
(Quests/a2q6.cpp) against d2d's.

    uv run python quest_tombs_steps.py gen 3000 1 > /tmp/cases.txt
    uv run python quest_tombs_steps.py game /tmp/cases.txt | tr -d '\\r' > /tmp/game.txt
    build/tests/test_quest_tombs_steps /tmp/cases.txt | diff /tmp/game.txt -
    uv run python quest_tombs_steps.py inc 700 1 | tr -d '\\r' > ../../tests/quest_tombs_steps_cases.inc
    uv run python quest_tombs_steps.py --mutation-check

A case line, all numbers; WORD is quest 14's 16 flags (bit n is bit n), STAFF quest 10's:

    init                    -> STATE LOG BASE WORD_INDEX
    block I                 -> COUNT, then NPC STRING GREET each (block I at 0x73b288)
    join WORD STAFF         -> STATE LOG PLACED_EARLIER PLACED TYRAEL_GONE STAFF
    chain STATE OPEN        -> STATE PASSED_ON
    talk NPC WORD STATE ARCANE SUMMONER TYRAEL_TALKS REWARDED
                            -> COUNT, then STRING GREET each (ARCANE, SUMMONER: the game's quest 12 and 13 done)
    alert NPC WORD STATE OPEN DURIEL_DEAD PORTAL            -> SHOWN
    log WORD RADAMENT_DONE STATE LOG OPEN                   -> LINE
    orifice MODE IN_HAND STAFF                              -> OPENED REFUSED PANEL
    staff RANGE TIMER then STAFF ITEMS LEVEL PARTY TRADING for each of 3 players (the first places it)
                            -> TICKS PLACED, then STAFF ITEMS each (ITEMS: 1 the staff, 2 the amulet, 4 the shaft)
    tyrael OPEN PORTAL then WORD LEVEL PARTY for each of 3 players (the first hears his 302)
                            -> STATE PORTAL, then WORD ACT_3_OPEN each
    closed NPC TOLD TYRAEL THANKED STATE WORD WORD WORD
                            -> LOG WORD WORD WORD (the talk closed: Jerhyn's 430, Tyrael's 302, Jerhyn's 442 heard in it)
    jerhyn SUN_STATE SUN_OPEN ARCANE_STATE ARCANE_OPEN STATE OPEN
                            -> STATE ARCANE_STATE after his 430 (the Tainted Sun's chain on to the Arcane Sanctuary's)
    joined RADAMENT SUN ARCANE WORD STAFF
                            -> their STATEs: the first player's join with these flags (quests 9, 11, 12, 14 and 10), then the chain
                               from Radament's record as FUN_00546270 runs it
    stairs TYPE ...         -> TAKEN WHICH (the units of the stairs' room, newest first; 5 is a warp)

FUN_0059d5b0 (the record's set-up) makes the record every case starts from.
`staff` is FUN_0059dd80 with the party through FUN_0059dbd0; `tyrael` is
FUN_0059cb20 with FUN_0059c860 (the Lair), 0x59c9a0 / 0x59c920 (the party) and
0x59c9f0 (the rest). Hooked and only logged: the portal, the packets, the modes.

What d2d answers otherwise (differs()): it credits only the one Tyrael talked to,
says nothing at an orifice without the staff, opens one with an item in the hand,
looks at no one off the orifice's level, takes a trading player's parts too, asks
the wrong quest for Drognan's line, and of several warps in the stairs' room takes
the newest where game.exe's last word is the oldest. `inc` leaves those out.
"""
# gaps-runs: 0x59d300 0x59dc70 0x59d5b0 0x59ca50 0x59c860 0x59dbd0 0x59d450 0x59d9d0
# gaps-runs: 0x5991c0 0x599230 0x59a480 0x59b500 0x59b530 0x59c760 0x59c6c0 0x544410 0x59c3c0 0x59cb20 0x59dd80 0x59c810 0x5452c0 0x544760 0x543790 0x5537d0 0x540510
import random

import _quest_world as rig

INIT = 0x59D5B0
SUN, TOMBS, FLAGS, STAFF_WORD, ARCANE_WORD, SUMMONER_WORD, RADAMENT_WORD = 0xA, 0xD, 14, 10, 12, 13, 7
CHAIN_STAND_IN = 0x592D00          # hooked: the Tainted Sun's chain step, but where the chain itself is asked
SUN_INIT, SUN_CHAIN, SUN_JOIN = 0x59EEA0, 0x59A480, 0x59A5D0
ARCANE, ARCANE_INIT, ARCANE_JOIN, RADAMENT, RADAMENT_INIT, RADAMENT_JOIN, RADAMENT_CHAIN = 0xB, 0x59F2A0, 0x59B530, 8, 0x599340, 0x599230, 0x5991C0
HANDLERS = {0xA0: 0x59C3C0, 0xA8: 0x59C760, 0xAC: 0x59D1C0, 0xC0: 0x59D050, 0xC8: 0x59C6B0, 0xCC: 0x59CB20, 0xD4: 0x59D4F0, 0xD8: 0x59D4D0,
            0xDC: 0x73B288, 0xE8: 0x59CA50, 0xEC: 0x59D300, 0xF0: 0x59D450}
REWARDED = 0x1C
LAIR, TYRAEL, TYRAEL_LINE, WARP = 73, 251, 302, 5
NPCS = (201, 201, 210, 251, 176, 175, 177, 202, 244, 178, 198, 199, 200)
PLACES = (LAIR, LAIR, 40, 66, 1, 75, 109)
MISSILE_ROW, MISSILE_SIZE, RANGE = 338, 0x1A4, 0x96
PARTS = ("hst", "vip", "msf")
MUTANTS = {
    "Jerhyn's balloon in state 1": (0x59D328, b"\x80\x7b\x0c\x01", b"\x80\x7b\x0c\x02"),
    "Jerhyn's balloon on bit 3": (0x59D34A, b"\x6a\x03", b"\x6a\x05"),
    "Radament's gate on the log": (0x59CA5A, b"\x6a\x07", b"\x6a\x08"),
    "the log's 5": (0x59CAB3, b"\xc6\x07\x05", b"\xc6\x07\x04"),
    "the log's 6": (0x59CACE, b"\xc6\x07\x06", b"\xc6\x07\x05"),
    "the chain at state 0": (0x59D453, b"\x80\x7e\x0c\x00", b"\x80\x7e\x0c\x01"),
    "the chain's next": (0x59D477, b"\xba\x0a\x00\x00\x00", b"\xba\x0b\x00\x00\x00"),
    "the mark from state 2": (0x59C6F1, b"\x80\x78\x0c\x02", b"\x80\x78\x0c\x03"),
    "the log after his thanks": (0x59C7DA, b"\xba\x06\x00\x00\x00", b"\xba\x05\x00\x00\x00"),
    "the Sun's chain at state 5": (0x59A483, b"\x80\x7e\x0c\x05", b"\x80\x7e\x0c\x04"),
    "the Sanctuary opened": (0x59B519, b"\xba\x01\x00\x00\x00", b"\xba\x02\x00\x00\x00"),
    "Radament's chain at state 5": (0x5991C3, b"\x80\x7e\x0c\x05", b"\x80\x7e\x0c\x02"),
    "the Lair": (0x59C8C3, b"\x83\xf8\x49", b"\x83\xf8\x42"),
    "credit past bit 4": (0x59C8E8, b"\x6a\x04", b"\x6a\x06"),
    "the party's act": (0x59C986, b"\x3c\x01", b"\x3c\x00"),
    "the rest's bit 14": (0x59CA31, b"\x6a\x0e", b"\x6a\x0c"),
    "the party done with the staff": (0x59DBE5, b"\x6a\x00", b"\x6a\x02"),
    "the staff party's act": (0x59DC0A, b"\x3c\x01", b"\x3c\x00"),
    "a trading member's parts": (0x59DC2F, b"\x75\x2a", b"\x90\x90"),
    "the staff's timer": (0x59DE32, b"\x83\xe9\x4b", b"\x83\xe9\x19"),
    "the orifice's staff": (0x59DD03, b"\x68hst ", b"\x68vip "),
    "the orifice's voice": (0x59DD15, b"\x8d\x50\x13", b"\x8d\x50\x12"),
    "a busy player's orifice": (0x59DCF9, b"\x83\xf8\x01", b"\x83\xf8\x02"),
    "Drognan's quiet": (0x59C61E, b"\x8d\x57\x0b", b"\x8d\x57\x0c"),
    "the stairs' warp": (0x59D9E4, b"\x83\x3e\x05", b"\x83\x3e\x02"),
}


def word(rng):
    """The quest's flags: mostly a few of the bits the code reads."""
    value = 0
    for bit, chance in ((0, .2), (2, .3), (3, .25), (4, .25), (5, .3), (6, .3), (7, .3), (8, .3), (9, .3), (10, .3), (11, .3), (13, .4), (14, .1), (15, .1)):
        value |= (rng.random() < chance) << bit
    return value


def gen(count, seed):
    """The fixed cases once, then `count` random ones."""
    rng = random.Random(seed)
    flag = lambda chance: int(rng.random() < chance)
    yield "init"
    yield from (f"block {index}" for index in range(7))
    yield from (f"orifice {mode} {held} {staff}" for mode in range(3) for held in (0, 1) for staff in (0, 1))
    yield from ("stairs", "stairs 5", "stairs 2 5", "stairs 5 2 1", "stairs 0 1 2 3 4", "stairs 2 5 5", "stairs 5 1 5 2 5")
    kinds = ("jerhyn", "joined", "closed", "join", "chain", "talk", "talk", "alert", "alert", "log", "log", "staff", "staff", "tyrael", "tyrael")
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind == "join":
            yield f"join {word(rng) & rng.choice((0xFFFF, 0x7FFE, 0x7FFE))} {flag(.4) | flag(.3) << 9 | flag(.3) << 13}"
        elif kind == "closed":
            yield f"closed {rng.choice((201, 201, 201, 251))} {flag(.5)} {flag(.5)} {flag(.5)} {rng.randrange(1, 6)} {' '.join(str(word(rng) & rng.choice((0xFFFE, 0xFFFF))) for _ in range(3))}"
        elif kind == "jerhyn":
            yield f"jerhyn {rng.choice((0, 1, 3, 4, 5, 5, 5))} {flag(.6)} {rng.choice((0, 0, 0, 1, 2, 4))} {flag(.8)} {rng.choice((0, 1, 1, 1, 2))} {flag(.8)}"
        elif kind == "joined":
            under_way = lambda done, *masks: 1 if rng.random() < done else word(rng) & rng.choice(masks)
            yield (f"joined {under_way(.6, 0x801C)} {under_way(.6, 0, 0x801E)} {under_way(.2, 0, 0, 0x3C)} {under_way(.1, 0, 0, 0x801C)} {flag(.3)}")
        elif kind == "chain":
            yield f"chain {rng.choice((0, 0, 1, 2, 3, 4, 5))} {flag(.7)}"
        elif kind == "talk":
            yield f"talk {rng.choice(NPCS)} {word(rng) & rng.choice((0xFFFF, 0xFFE7, 0xDFE6))} {rng.randrange(6)} {flag(.5)} {flag(.5)} {flag(.6)} {flag(.2)}"
        elif kind == "alert":
            yield f"alert {rng.choice(NPCS)} {word(rng)} {rng.randrange(6)} {flag(.7)} {flag(.6)} {flag(.4)}"
        elif kind == "log":
            yield f"log {word(rng) & rng.choice((0xFFFF, 0xFFFE, 0xFFE6))} {flag(.8)} {rng.randrange(6)} {rng.choice((0, 1, 2, 3, 4, 5, 6, 13))} {flag(.8)}"
        elif kind == "staff":
            level = 66
            here = flag(.6)
            players = [f"{flag(.3) | flag(.3) << 1 | flag(.2) << 13} {rng.randrange(8)} {level if not index or here else rng.choice(PLACES)} {rng.choice((-1, 1, 1, 2))} {flag(.1)}"
                       for index in range(3)]
            yield f"staff {rng.choice((440, 440, 75, 94, 95, 0, rng.randrange(2000)))} {flag(.2)} {' '.join(players)}"
        else:
            players = [f"{word(rng) & rng.choice((0xFFFF, 0xDFE6, 0xDFE7))} {rng.choice(PLACES) if index else LAIR} {rng.choice((-1, 1, 1, 2))}" for index in range(3)]
            yield f"tyrael {flag(.85)} {flag(.15)} {' '.join(players)}"


class Tombs(rig.World):
    """The world with a2q6's record and what its functions call out to."""

    def __init__(self, exe=None):
        """Three players, an NPC, an object with its room and the hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc, self.object, self.path = e.alloc(0x100), e.alloc(0x100), e.alloc(0x40)
        self.place = rig.Player(self, 100)
        self.place.level, self.place.room = 66, e.alloc(0x100)
        self.units[self.object] = self.place
        self.rooms[self.place.room] = self.place
        self.room_units = [e.alloc(0x100) for _ in range(8)]
        tables, missiles = e.alloc(0x1000), e.alloc(MISSILE_SIZE * (MISSILE_ROW + 1))
        e.w32(0x744304, tables)
        e.w32(tables + 0xB6C, MISSILE_ROW + 1)
        e.w32(tables + 0xB64, missiles)
        self.range = missiles + MISSILE_SIZE * MISSILE_ROW + RANGE
        self.busy = self.portal = 0
        e.hook(0x5531C0, lambda e: self.reg("ECX"), 1)
        e.hook(0x45AE20, lambda e: 50, 0)
        e.hook(0x45ADF0, lambda e: 50, 0)
        e.hook(0x535060, lambda e: self.busy, 0)
        e.hook(0x544160, self.take, 1)
        e.hook(0x5678A0, lambda e: self.units[self.reg("EDX")].busy, 1)
        e.hook(0x463740, lambda e: 0, 1)
        self.logged("chain", CHAIN_STAND_IN, 0, "ECX", answer=1)
        self.logged("line", 0x6612F0, 3)
        self.logged("mode", 0x624690, 2)
        self.logged("portal", 0x56D130, 7, "ECX", "EDX", answer=1)
        self.logged("act", 0x538680, 1, "ECX", "EDX")
        self.logged("news", 0x545920, 1, "ECX", "EDX")
        self.logged("event", 0x545760, 0, "EDX")
        self.logged("timer", 0x543F10, 1, "ECX", "EDX")
        self.logged("room", 0x61AED0, 2)
        self.logged("using", 0x554120, 3)
        self.logged("panel", 0x53D8D0, 0, "ECX")
        self.logged("npc", 0x545780, 1)
        self.logged("sky", 0x53C900, 0)
        self.logged("dark", 0x61C450, 1)
        self.logged("warp", 0x5550B0, 1, "ECX", "EDX")

    def take(self, e):
        """FUN_00544160: one of the item goes."""
        name = next(key for key, value in rig.CODES.items() if value == e.arg(0))
        self.units[self.reg("EDX")].items[name] = 0
        return 0

    def start(self):
        """A new record from FUN_0059d5b0, with the Tainted Sun's beside it."""
        self.reset()
        out = self.record(TOMBS, INIT)
        sun, _ = self.record(SUN)
        self.e.w32(sun + 0xF0, CHAIN_STAND_IN)
        self.e.mu.mem_write(self.object, bytes(0x100))
        self.e.w32(self.object, 2)
        self.e.w32(self.object + 0x2C, self.path)
        for player in self.players:
            player.level, player.party, player.busy = 40, -1, 0
        self.set_parties()
        self.busy = 0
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
        state = world.byte(record + 0xC)
        e.call(0x59D450, ecx=record, require_return=True)
        passed = [line[1] for line in world.log if line[0] == "chain"]
        if passed != [world.records[SUN][0]]:
            raise rig.Unexpected("the chain's next record")
        return [state, world.byte(record + 0xB), world.byte(record + 0xD), e.r32(record + 0xE0)]
    if kind == "block":
        return world.talk_block(record, f[0])
    if kind == "join":
        world.word(lead, FLAGS, f[0])
        world.word(lead, STAFF_WORD, f[1])
        e.call(0x59D4F0, ecx=record, edx=event, require_return=True)
        return [world.byte(record + 0xC), world.byte(record + 0xB), world.byte(data + 0xC), world.byte(data + 0xD), world.byte(data + 0x3D), world.word(lead, STAFF_WORD)]
    if kind == "closed":
        for player, flags in zip(world.players, f[5:], strict=True):
            world.word(player, FLAGS, flags)
        e.w32(world.npc + 4, f[0])
        for offset, value in zip((8, 9, 0xA), f[1:4], strict=True):
            world.put(data + offset, value)
        world.put(record + 0xC, f[4])
        e.call(0x59C760, ecx=record, edx=event, require_return=True)
        return [world.byte(record + 0xB)] + [world.word(player, FLAGS) for player in world.players]
    if kind == "jerhyn":
        sun, arcane = world.records[SUN][0], world.record(ARCANE, ARCANE_INIT)[0]
        e.w32(sun + 0xF0, SUN_CHAIN)
        e.w32(sun + 0x10, ARCANE)
        for at, quest_state, is_open in ((sun, f[0], f[1]), (arcane, f[2], f[3]), (record, f[4], f[5])):
            world.put(at + 0xC, quest_state)
            world.put(at + 9, is_open)
        e.w32(event + 0x14, NPCS[0])
        e.w32(event + 0x18, 430)
        e.call(0x59CB20, ecx=record, edx=event, require_return=True)
        return [world.byte(record + 0xC), world.byte(arcane + 0xC)]
    if kind == "joined":
        radament, sun, arcane = (world.record(number, init)[0] for number, init in ((RADAMENT, RADAMENT_INIT), (SUN, SUN_INIT), (ARCANE, ARCANE_INIT)))
        for quest, flags in zip((9, 11, 12, FLAGS, STAFF_WORD), f, strict=True):
            world.word(lead, quest, flags)
        for number, flags in zip((RADAMENT, SUN, ARCANE, TOMBS), f, strict=False):
            if flags & 0x8001:                                                   # done or closed: shut for the game
                e.call(0x544410, ecx=number, regs={"eax": world.game}, require_return=True)
        for at, join in ((radament, RADAMENT_JOIN), (sun, SUN_JOIN), (arcane, ARCANE_JOIN), (record, 0x59D4F0)):
            e.call(join, ecx=at, edx=event, require_return=True)
        e.call(RADAMENT_CHAIN, ecx=radament, require_return=True)
        return [world.byte(at + 0xC) for at in (radament, sun, arcane, record)]
    if kind == "chain":
        world.put(record + 0xC, f[0])
        world.put(record + 9, f[1])
        e.call(0x59D450, ecx=record, require_return=True)
        return [world.byte(record + 0xC), world.count("chain")]
    if kind == "talk":
        npc, flags, state, arcane, summoner, talks, rewarded = f
        world.word(lead, FLAGS, flags)
        world.flags_word(world.game_bytes, ARCANE_WORD, arcane << 13)
        world.flags_word(world.game_bytes, SUMMONER_WORD, summoner << 13)
        world.put(record + 0xC, state)
        world.put(data + 0x18, 2 * talks)
        if rewarded:
            world.enlist(record + REWARDED, lead)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x59C3C0, ecx=record, edx=event, require_return=True)
        said = [line for line in world.log if line[0] == "line"]
        return [len(said)] + [value for _, _, string, greet in said for value in (string, int(greet != 2))]
    if kind == "alert":
        npc, flags, state, is_open, dead, portal = f
        world.word(lead, FLAGS, flags)
        world.put(record + 0xC, state)
        world.put(record + 9, is_open)
        world.put(data + 1, dead)
        world.put(data + 0xF, portal)
        return [e.call(0x59D300, lead.unit, lead.buffer, ecx=record, edx=npc, require_return=True) & 0xFF]
    if kind == "log":
        flags, radament, state, log, is_open = f
        world.word(lead, FLAGS, flags)
        world.word(lead, RADAMENT_WORD, radament)
        world.put(record + 0xC, state)
        world.put(record + 0xB, log)
        world.put(record + 9, is_open)
        world.put(world.event, 0xEE)
        e.call(0x59CA50, lead.unit, lead.buffer, world.event, ecx=record, require_return=True)
        return [world.byte(world.event)]
    if kind == "orifice":
        mode, world.busy, staff = f
        lead.items = {"hst": staff}
        e.w32(world.object + 0x10, mode)
        e.w32(world.object + 0xC, 77)
        event = world.operate(lead, world.object, {8: lead.unit})
        e.call(0x59DC70, ecx=event, require_return=True)
        opened = world.count("mode", world.object, 1)
        if world.count("using", lead.unit, 2, 77) != opened or world.count("mode") != opened:
            raise rig.Unexpected("the orifice's user or its mode")
        return [opened, world.count("sound", lead.unit, 0x13), world.count("panel", lead.unit)]
    if kind == "staff":
        world.put(world.range, f[0], 2)
        world.put(data + 3, f[1])
        for index, player in enumerate(world.players):
            flags, items, player.level, player.party, player.busy = f[2 + 5 * index:7 + 5 * index]
            world.word(player, STAFF_WORD, flags)
            player.items = {code: items >> bit & 1 for bit, code in enumerate(PARTS)}
        world.set_parties()
        e.call(0x59DD80, world.object, ecx=world.game, edx=lead.unit, require_return=True)
        timers = [line for line in world.log if line[0] == "timer"]
        if world.count("timer", record, 0x59D870) != 1 - f[1] or [line[1] & 0xFF for line in world.log if line[0] == "event"] != [3]:
            raise rig.Unexpected("the way down's timer or the light show")
        ticks = timers[0][3] if timers else 0
        return ([ticks - (ticks >> 31 << 32), world.byte(data + 0xD)]
                + [value for player in world.players for value in
                   (world.word(player, STAFF_WORD), sum(player.items[code] << bit for bit, code in enumerate(PARTS)))])
    if kind == "tyrael":
        is_open, portal = f[:2]
        world.put(record + 9, is_open)
        world.put(data + 0xF, portal)
        for index, player in enumerate(world.players):
            flags, player.level, player.party = f[2 + 3 * index:5 + 3 * index]
            world.word(player, FLAGS, flags)
        world.set_parties()
        e.w32(event + 0x14, TYRAEL)
        e.w32(event + 0x18, TYRAEL_LINE)
        e.call(0x59CB20, ecx=record, edx=event, require_return=True)
        if world.count("portal", world.game, lead.unit) != (is_open and not portal) or world.count("act") != sum(world.count("act", player.unit, 2) for player in world.players):
            raise rig.Unexpected("the portal or the act")
        return [world.byte(record + 0xC), world.byte(data + 0xF)] + [value for player in world.players for value in (world.word(player, FLAGS), world.count("act", player.unit, 2))]
    units = [*world.room_units[:len(f)], 0]                                      # stairs
    e.w32(world.place.room + 0x74, units[0])
    for unit, after, unit_type in zip(units, units[1:], f):
        e.w32(unit, unit_type)
        e.w32(unit + 0xE8, after)
    event = world.operate(lead, world.object, {8: lead.unit})
    e.call(0x59D9D0, ecx=event, require_return=True)
    taken = [line for line in world.log if line[0] == "warp"]
    if any(line[1:3] != (world.game, lead.unit) for line in taken) or [line[3] for line in taken] != [unit for unit, unit_type in zip(units, f) if unit_type == WARP]:
        raise rig.Unexpected("the warps the stairs use")
    return [int(bool(taken)), units.index(taken[-1][3]) if taken else 0]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Tombs(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


def differs(case, got):
    """The cases d2d answers otherwise, told from game.exe's answer."""
    kind, *rest = case.split()
    fields, out = [int(one) for one in rest], [int(one) for one in got.split()]
    if kind == "stairs":
        return fields.count(WARP) > 1
    if kind == "staff":
        return any(out[2 + 2 * index] != fields[2 + 5 * index] and out[3 + 2 * index] for index in (1, 2))   # one trading keeps the parts
    return False


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_tombs_steps.py", gen, answers, MUTANTS, differs)
