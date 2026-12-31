#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Act 5 opening (a5q0) and Siege on Harrogath (a5q1) against game.exe 1.14d.

    uv run python quest_siege_steps.py --exe /path/to/Game.exe --mutation-check
    uv run python quest_siege_steps.py --exe /path/to/Game.exe gen 3000 1 > /tmp/siege.txt
    uv run python quest_siege_steps.py --exe /path/to/Game.exe game /tmp/siege.txt | tr -d '\\r' > /tmp/siege_game.txt
    uv run python quest_siege_steps.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/quest_siege_steps_cases.inc

A case line, all numbers; WORD is the 16 flags of quest word 0x23 (Siege on
Harrogath), INTROS packs NPC intro bits 30..34 into bits 0..4 (Anya 30, Malah
31, Nihlathak 32, Qual-Kehk 33, Cain 34):

    init                                    -> STATE LOG BASE NEXT WORD A5Q0_WORD A5Q0_LOG
    intro_block I                           -> COUNT, then NPC STRING GREET each
    block I                                 -> COUNT, then NPC STRING GREET each
    intro_talk NPC CLASS INTROS             -> COUNT, then STRING GREET each
    intro_alert NPC INTROS                  -> SHOWN
    intro_said NPC STRING INTROS STATE OPEN -> NEW_INTROS A5Q1_STATE
    join WORD MALAH                         -> STATE LOG OPEN
    chain STATE OPEN                        -> STATE PASSED_ON
    talk NPC WORD STATE OPEN                -> COUNT, then STRING GREET each
    alert NPC WORD STATE OPEN               -> SHOWN
    log WORD STATE LOG OPEN                 -> LOG_STATE
    said NPC STRING WORD STATE LOG OPEN     -> STATE LOG TOLD REWARD CHAIN WORD
    closed NPC TOLD REWARD LOG              -> LOG TOLD REWARD NEWS
    shenk_seen OPEN LOG SUPER               -> LOG NEWS
    level FROM INTO WORD STATE LOG OPEN     -> STATE LOG WORD
    told W0 W1 W2                           -> W0 W1 W2 (3 players marked on 20077)
    crowd FROM INTO STATE LOG W0 W1 W2      -> STATE LOG W0 W1 W2 (3 players marked on enter)
    shenk OPEN LOG W0 POS0 P0 W1 POS1 P1 W2 POS2 P2
                                            -> LOG W0 W1 W2 VOICE_MASK

0x0058ea50 (a5q0) and FUN_005876e0 (a5q1) build the records every case starts
from. Intro bit storage is wired so FUN_005723c0 and FUN_00572360 run unhooked.
"""
# gaps-runs: 0x586b50 0x586c40 0x586c50 0x586c80 0x586ce0 0x586d80 0x586de0 0x586e70 0x586ff0
# gaps-runs: 0x587100 0x5871c0 0x587240 0x587290 0x5872f0 0x587330 0x5873e0 0x5874e0 0x587560
# gaps-runs: 0x5875f0 0x5876e0 0x587900 0x58e990 0x58ea50 0x543790 0x544300 0x544350 0x5537d0
# gaps-runs: 0x540510 0x572360 0x5723c0
import random

import _quest_world as rig

A5Q0_INIT = 0x58EA50
A5Q1_INIT = 0x5876E0
A5Q0, A5Q1, A5Q2, FLAGS = 0x26, 0x1F, 0x20, 0x23

A5Q0_HANDLERS = {0xA0: 0x586B50, 0xCC: 0x58E990, 0xDC: 0x732FF8, 0xE0: 0x2A, 0xE8: 0x586C40, 0xEC: 0x586C50}
A5Q1_HANDLERS = {
    0xA0: 0x586FF0, 0xA8: 0x586D80, 0xAC: 0x5873E0, 0xC0: 0x587330, 0xC8: 0x5870D0, 0xCC: 0x586E70,
    0xD4: 0x5875F0, 0xDC: 0x733308, 0xE0: 0x23, 0xE8: 0x586CE0, 0xEC: 0x5874E0, 0xF0: 0x587560, 0x10: 0x20,
}

LARZUK, ANYA, MALAH, NIHLA, QUAL, CAIN = 511, 512, 513, 514, 515, 520
INTRO_NPCS = (ANYA, MALAH, NIHLA, QUAL, CAIN, LARZUK, 500)
SIEGE_NPCS = (LARZUK, LARZUK, ANYA, MALAH, NIHLA, QUAL, CAIN, 500)
INTRO_STRINGS = (
    (ANYA, 20014), (MALAH, 20037), (MALAH, 20038), (MALAH, 20039),
    (NIHLA, 20053), (NIHLA, 20054), (NIHLA, 20055),
    (QUAL, 20065), (QUAL, 20066), (QUAL, 20067),
    (CAIN, 20003), (LARZUK, 20077), (MALAH, 20003),
)
SIEGE_SAID = ((LARZUK, 20077), (LARZUK, 20077), (LARZUK, 20090), (LARZUK, 20090), (LARZUK, 20078), (MALAH, 20077))
LEVELS = (1, 109, 110, 111, 112, 113, 114, 120)
CHAIN_STAND_IN = 0x5883E0

MUTANTS = {
    "a5q0 Malah class 4": (0x586B9D, b"\xbb\x04\x00\x00\x00", b"\xbb\x05\x00\x00\x00"),
    "a5q0 alert NPC": (0x586C53, b"\x81\xfa\x01\x02\x00\x00", b"\x81\xfa\x02\x02\x00\x00"),
    "a5q0 Malah intro string": (0x58E9BC, b"\x66\x3d\x47\x4e", b"\x66\x3d\x48\x4e"),
    "a5q1 log state >= 5": (0x586D39, b"\x80\x7f\x0c\x05", b"\x80\x7f\x0c\x04"),
    "a5q1 log bit 5": (0x586D53, b"\x6a\x05", b"\x6a\x06"),
    "a5q1 talk_closed told flag": (0x586D99, b"\x80\x7f\x08\x01", b"\x80\x7f\x08\x02"),
    "a5q1 mark log==2 -> bit 4": (0x586E3E, b"\x80\x78\x0b\x02", b"\x80\x78\x0b\x03"),
    "a5q1 Larzuk 20077": (0x586EAD, b"\x66\x3d\x6d\x4e", b"\x66\x3d\x6e\x4e"),
    "a5q1 Larzuk 20090": (0x586EF6, b"\x66\x3d\x7a\x4e", b"\x66\x3d\x7b\x4e"),
    "a5q1 talk state < 4": (0x587091, b"\x3c\x04", b"\x3c\x03"),
    "a5q1 Shenk near bit 1": (0x587199, b"\x6a\x01", b"\x6a\x02"),
    "a5q1 enter barricades range": (0x5873EA, b"\x83\xf8\x02", b"\x83\xf8\x01"),
    "a5q1 enter from Harrogath": (0x587437, b"\x83\xf9\x6d", b"\x83\xf9\x6e"),
    "a5q1 alert Larzuk": (0x5874E3, b"\x81\xfa\xff\x01\x00\x00", b"\x81\xfa\x00\x02\x00\x00"),
    "a5q1 chain state == 5": (0x587563, b"\x80\x7e\x0c\x05", b"\x80\x7e\x0c\x04"),
    "a5q1 join bit 4": (0x587656, b"\x6a\x04", b"\x6a\x03"),
    "a5q1 Shenk superunique 0x2a": (0x587927, b"\x66\x3d\x2a\x00", b"\x66\x3d\x2b\x00"),
}


def word(rng):
    """Quest word 0x23 flags biased toward the bits a5q1 checks."""
    value = 0
    for bit, chance in ((0, 0.15), (1, 0.28), (2, 0.25), (3, 0.25), (4, 0.25), (5, 0.25), (13, 0.25), (14, 0.2), (15, 0.1)):
        value |= (rng.random() < chance) << bit
    return value


def gen(count, seed):
    """Fixed cases once, then `count` random ones."""
    rng = random.Random(seed)
    yield "init"
    yield from (f"intro_block {index}" for index in range(3))
    yield from (f"block {index}" for index in range(5))
    kinds = (
        "intro_talk", "intro_talk", "intro_alert", "intro_said", "intro_said",
        "join", "chain", "talk", "talk", "alert", "log", "log",
        "said", "said", "closed", "shenk_seen", "level", "level",
        "told", "crowd", "crowd", "shenk", "shenk",
    )
    flag = lambda chance: int(rng.random() < chance)
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind == "intro_talk":
            yield f"intro_talk {rng.choice(INTRO_NPCS)} {rng.randrange(7)} {rng.randrange(32)}"
        elif kind == "intro_alert":
            yield f"intro_alert {rng.choice(INTRO_NPCS)} {rng.randrange(32)}"
        elif kind == "intro_said":
            npc, string = rng.choice(INTRO_STRINGS)
            yield f"intro_said {npc} {string} {rng.randrange(32)} {rng.randrange(6)} {flag(0.8)}"
        elif kind == "join":
            yield f"join {word(rng)} {flag(0.5)}"
        elif kind == "chain":
            yield f"chain {rng.randrange(6)} {flag(0.7)}"
        elif kind in ("talk", "alert"):
            yield f"{kind} {rng.choice(SIEGE_NPCS)} {word(rng)} {rng.randrange(6)} {flag(0.85)}"
        elif kind == "log":
            yield f"log {word(rng)} {rng.randrange(7)} {rng.randrange(6)} {flag(0.8)}"
        elif kind == "said":
            npc, string = rng.choice(SIEGE_SAID)
            yield f"said {npc} {string} {word(rng)} {rng.randrange(6)} {rng.randrange(5)} {flag(0.85)}"
        elif kind == "closed":
            yield f"closed {rng.choice((LARZUK, LARZUK, MALAH))} {flag(0.5)} {flag(0.5)} {rng.randrange(5)}"
        elif kind == "shenk_seen":
            yield f"shenk_seen {flag(0.75)} {rng.randrange(5)} {rng.choice((0x2A, 0x2A, 0x2B, 0))}"
        elif kind == "level":
            yield f"level {rng.choice((1, 109, 109, 110, 113))} {rng.choice(LEVELS)} {word(rng)} {rng.randrange(6)} {rng.randrange(4)} {flag(0.85)}"
        elif kind == "told":
            yield f"told {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
        elif kind == "crowd":
            yield f"crowd {rng.choice((109, 109, 110, 113))} {rng.choice((109, 110, 111, 112, 113))} {rng.randrange(4)} {rng.randrange(4)} {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
        else:
            parts = []
            for index in range(3):
                pos = rng.choice((2, 3, 4) if index == 0 else (0, 1, 2, 3, 4))
                parts.append(f"{word(rng)} {pos} {rng.choice((-1, 0, 0, 1))}")
            yield f"shenk {flag(0.8)} {rng.randrange(5)} " + " ".join(parts)


class Siege(rig.World):
    """The world with a5q0, a5q1, real intro bit buffers and room adjacency."""

    def __init__(self, exe=None):
        """Set up three players, intro buffers, Shenk's monster and hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc = e.alloc(0x100)
        self.monster = e.alloc(0x100)
        self.boss_room = e.alloc(0x40)
        self.adj_room = e.alloc(0x40)
        self.far_room = e.alloc(0x40)
        self.town_a1_room = e.alloc(0x40)
        self.town_a5_room = e.alloc(0x40)
        self.adj_buf = e.alloc(4)
        e.w32(self.adj_buf, self.boss_room)
        self.monster_place = rig.Player(self, 100)
        self.monster_place.room = self.boss_room
        self.units[self.monster] = self.monster_place
        self.rooms[self.boss_room] = type("RoomInfo", (), {"level": 110})()
        self.rooms[self.adj_room] = type("RoomInfo", (), {"level": 110})()
        self.rooms[self.far_room] = type("RoomInfo", (), {"level": 110})()
        self.rooms[self.town_a1_room] = type("RoomInfo", (), {"level": 1})()
        self.rooms[self.town_a5_room] = type("RoomInfo", (), {"level": 109})()
        self.intro_bits = []
        for player in self.players:
            bits = e.alloc(8)
            inner = e.alloc(4)
            outer = e.alloc(4)
            e.w32(inner, bits)
            e.w32(outer, inner)
            for diff in range(3):
                e.w32(player.data + 0x60 + 4 * diff, outer)
            self.intro_bits.append(bits)
        self.super_id = 0x2A
        e.hook(0x5A01E0, lambda e: self.super_id, 0)
        e.hook(0x6427F0, lambda e: 4 if e.arg(0) >= 109 else 0, 1)
        e.hook(0x619790, self.near_rooms, 3)
        self.logged("line", 0x6612F0, 3)
        self.logged("npc", 0x545780, 1)
        self.logged("news", 0x544190, 1, "EDX")
        self.logged("news_direct", 0x545920, 1, "ECX")
        self.logged("event_f", 0x545760, 0)
        self.logged("chain", CHAIN_STAND_IN, 0, answer=1)

    def near_rooms(self, e):
        """FUN_00619790: only adj_room is adjacent to boss_room."""
        room, out_list, out_count = e.arg(0), e.arg(1), e.arg(2)
        if room == self.adj_room:
            e.w32(out_list, self.adj_buf)
            e.w32(out_count, 1)
        else:
            e.w32(out_list, 0)
            e.w32(out_count, 0)
        return 0

    def set_intros(self, index, packed):
        """Write intro bits 30..34 from 5-bit `packed`."""
        mask = (packed & 0x1F) << 30
        self.e.mu.mem_write(self.intro_bits[index], mask.to_bytes(8, "little"))

    def get_intros(self, index):
        """Read intro bits 30..34 back as a 5-bit integer."""
        raw = int.from_bytes(self.e.read(self.intro_bits[index], 8), "little")
        return (raw >> 30) & 0x1F

    def start(self):
        """Create fresh a5q0, a5q1 and a5q2 (chain stand-in) records."""
        self.reset()
        self.put(self.game + 0x6D, 0)
        self.put(self.game + 0x6A, 3)
        for index in range(len(self.players)):
            self.set_intros(index, 0)
            self.players[index].party = -1
            self.players[index].level = 109
        self.set_parties()
        a5q0 = self.record(A5Q0, A5Q0_INIT)
        a5q1 = self.record(A5Q1, A5Q1_INIT)
        a5q2, _ = self.record(A5Q2)
        self.e.w32(a5q2 + 0xF0, CHAIN_STAND_IN)
        return a5q0, a5q1


def lines(world):
    """The messages FUN_00543790 listed: count, then (string, is_greeting) pairs."""
    said = [line for line in world.log if line[0] == "line"]
    return [len(said)] + [value for _, _, string, kind in said for value in (string, int(kind != 2))]


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    f = [int(one) for one in rest]
    (rec0, _), (rec1, data1) = world.start()
    lead = world.players[0]
    event = world.operate(lead, 0, {8: world.npc, 0xC: lead.unit})
    byte = lambda addr: world.byte(addr)
    state1 = lambda: [byte(rec1 + 0xC), byte(rec1 + 0xB)]

    def put_state1(quest_state, log, is_open):
        world.put(rec1 + 0xC, quest_state)
        world.put(rec1 + 0xB, log)
        world.put(rec1 + 9, is_open)

    if kind == "init":
        for offset, expected in A5Q0_HANDLERS.items():
            if e.r32(rec0 + offset) != expected:
                raise rig.Unexpected(f"a5q0 +{offset:#x} is {e.r32(rec0 + offset):#x}")
        for offset, expected in A5Q1_HANDLERS.items():
            if e.r32(rec1 + offset) != expected:
                raise rig.Unexpected(f"a5q1 +{offset:#x} is {e.r32(rec1 + offset):#x}")
        e.w32(event + 0x20, 0xEE)
        e.call(0x586C40, 0, lead.buffer, event + 0x20, ecx=rec0, edx=lead.unit, require_return=True)
        return state1() + [byte(rec1 + 0xD), e.r32(rec1 + 0x10), e.r32(rec1 + 0xE0), e.r32(rec0 + 0xE0), byte(event + 0x20)]
    if kind == "intro_block":
        return world.talk_block(rec0, f[0])
    if kind == "block":
        return world.talk_block(rec1, f[0])
    if kind == "intro_talk":
        npc, cls, intros = f
        world.set_intros(0, intros)
        e.w32(lead.unit + 4, cls)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x586B50, ecx=rec0, edx=event, require_return=True)
        return lines(world)
    if kind == "intro_alert":
        npc, intros = f
        world.set_intros(0, intros)
        return [e.call(0x586C50, lead.unit, lead.buffer, 0, ecx=rec0, edx=npc, require_return=True) & 0xFF]
    if kind == "intro_said":
        npc, string, intros, quest_state, is_open = f
        world.set_intros(0, intros)
        put_state1(quest_state, 0, is_open)
        e.w32(event + 0x14, npc)
        world.put(event + 0x18, string, 2)
        e.call(0x58E990, ecx=rec0, edx=event, require_return=True)
        return [world.get_intros(0), byte(rec1 + 0xC)]
    if kind == "join":
        flags, malah = f
        world.word(lead, FLAGS, flags)
        world.set_intros(0, 2 if malah else 0)
        is_open = int(not (flags & ((1 << 0) | (1 << 15))))
        world.put(rec1 + 9, is_open)
        e.call(0x5875F0, ecx=rec1, edx=event, require_return=True)
        return state1() + [byte(rec1 + 9)]
    if kind == "chain":
        quest_state, is_open = f
        put_state1(quest_state, 0, is_open)
        e.call(0x587560, ecx=rec1, require_return=True)
        return [byte(rec1 + 0xC), world.count("chain")]
    if kind == "talk":
        npc, flags, quest_state, is_open = f
        world.word(lead, FLAGS, flags)
        put_state1(quest_state, 0, is_open)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x586FF0, ecx=rec1, edx=event, require_return=True)
        return lines(world)
    if kind == "alert":
        npc, flags, quest_state, is_open = f
        world.word(lead, FLAGS, flags)
        put_state1(quest_state, 0, is_open)
        return [e.call(0x5874E0, lead.unit, lead.buffer, 0, ecx=rec1, edx=npc, require_return=True) & 0xFF]
    if kind == "log":
        flags, quest_state, log, is_open = f
        world.word(lead, FLAGS, flags)
        put_state1(quest_state, log, is_open)
        e.w32(event + 0x20, 0xEE)
        e.call(0x586CE0, 0, lead.buffer, event + 0x20, ecx=rec1, edx=lead.unit, require_return=True)
        return [byte(event + 0x20)]
    if kind == "said":
        npc, string, flags, quest_state, log, is_open = f
        world.word(lead, FLAGS, flags)
        put_state1(quest_state, log, is_open)
        world.put(event + 0x14, npc, 2)
        world.put(event + 0x18, string, 2)
        e.call(0x586E70, ecx=rec1, edx=event, require_return=True)
        return state1() + [byte(data1 + 8), byte(data1 + 0x16), world.count("chain"), world.word(lead, FLAGS)]
    if kind == "closed":
        npc, told, reward, log = f
        e.w32(world.npc + 4, npc)
        world.put(data1 + 8, told)
        world.put(data1 + 0x16, reward)
        world.put(rec1 + 0xB, log)
        e.call(0x586D80, ecx=rec1, edx=event, require_return=True)
        return [byte(rec1 + 0xB), byte(data1 + 8), byte(data1 + 0x16), int(world.count("news") > 0)]
    if kind == "shenk_seen":
        is_open, log, super_id = f
        put_state1(0, log, is_open)
        world.super_id = super_id
        e.call(0x587900, ecx=world.game, edx=world.monster, require_return=True)
        return [byte(rec1 + 0xB), int(world.count("news") > 0)]
    if kind == "level":
        came, into, flags, quest_state, log, is_open = f
        world.word(lead, FLAGS, flags)
        put_state1(quest_state, log, is_open)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x5873E0, ecx=rec1, edx=event, require_return=True)
        return state1() + [world.word(lead, FLAGS)]
    if kind == "told":
        for player, flags in zip(world.players, f):
            world.word(player, FLAGS, flags)
        put_state1(1, 0, 1)
        world.put(event + 0x14, LARZUK, 2)
        world.put(event + 0x18, 20077, 2)
        e.call(0x586E70, ecx=rec1, edx=event, require_return=True)
        return [world.word(player, FLAGS) for player in world.players]
    if kind == "crowd":
        came, into, quest_state, log, *words = f
        for player, flags in zip(world.players, words):
            world.word(player, FLAGS, flags)
        put_state1(quest_state, log, 1)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x5873E0, ecx=rec1, edx=event, require_return=True)
        return state1() + [world.word(player, FLAGS) for player in world.players]
    is_open, log = f[0], f[1]
    put_state1(3, log, is_open)
    for index in range(3):
        flags, pos, party = f[2 + 3 * index : 5 + 3 * index]
        player = world.players[index]
        world.word(player, FLAGS, flags)
        player.party = party
        if pos == 0:
            player.level = 1
            player.room = world.town_a1_room
        elif pos == 1:
            player.level = 109
            player.room = world.town_a5_room
        elif pos == 2:
            player.level = 110
            player.room = world.boss_room
        elif pos == 3:
            player.level = 110
            player.room = world.adj_room
        else:
            player.level = 110
            player.room = world.far_room
    world.set_parties()
    death = world.operate(lead, 0, {8: world.monster, 0xC: lead.unit})
    e.call(0x587330, ecx=rec1, edx=death, require_return=True)
    voice_mask = 0
    for entry in world.log:
        if entry[0] == "sound" and entry[2] == 0x50:
            for index, player in enumerate(world.players):
                if entry[1] == player.unit:
                    voice_mask |= 1 << index
    return [byte(rec1 + 0xB)] + [world.word(player, FLAGS) for player in world.players] + [voice_mask]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = Siege(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_siege_steps.py", gen, answers, MUTANTS)
