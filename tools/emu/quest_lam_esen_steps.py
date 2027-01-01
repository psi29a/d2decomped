#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Act 3 opening (a3q0) and Lam Esen's Tome (a3q1) against game.exe 1.14d.

    uv run python quest_lam_esen_steps.py --exe /path/to/Game.exe --mutation-check
    uv run python quest_lam_esen_steps.py --exe /path/to/Game.exe gen 3000 1 > /tmp/lamesen.txt
    uv run python quest_lam_esen_steps.py --exe /path/to/Game.exe game /tmp/lamesen.txt | tr -d '\\r' > /tmp/lamesen_game.txt
    uv run python quest_lam_esen_steps.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/quest_lam_esen_steps_cases.inc

A case line, all numbers; WORD is the 16 flags of quest word 0x11 (Lam Esen's
Tome) or word 0x10 (Hratli's greeting, hratli_* cases):

    init                                    -> STATE LOG BASE NEXT WORD A3Q0_WORD A3Q0_LOG
    block I                                 -> COUNT, then NPC STRING GREET each
    hratli_talk NPC CLS WORD                -> COUNT, then STRING GREET each
    hratli_alert NPC WORD                   -> SHOWN
    hratli_said NPC STRING WORD             -> WORD GAME_BIT13
    hratli_join WORD                        -> GAME_BIT13
    join WORD HAS_TOME                      -> STATE LOG HOLDERS TAKEN HELD IN_LIST GAME_BIT13
    chain STATE OPEN                        -> STATE PASSED_ON
    talk NPC WORD STATE OPEN HAS_TOME REW   -> COUNT, then STRING GREET each
    alert NPC WORD STATE HAS_TOME           -> SHOWN
    log A2DONE WORD STATE OPEN HAS PARTNER HELD HOLDERS SP LEVEL
                                            -> LOG_STATE
    take OPEN STAND_MODE WORD STATE LOG     -> DROPPED TAKEN HELD HOLDERS STATE LOG NEWS
    pickup OPEN                             -> STATE LOG NEWS IN_LIST
    drop OPEN WAS_HOLDER                    -> STATE LOG NEWS IN_LIST
    enter FROM INTO WORD STATE LOG OPEN REW -> STATE LOG NEWS STILL_REW WORD
    said NPC STR WORD STATE LOG OPEN HAS FIRST LEVEL
                                            -> STATE LOG TOOK PTS FIRST REW CHAIN GBIT13 WORD
    closed NPC CLS FLOURISH MATCH           -> PLAYED FLOURISH
    told W0 W1 W2                           -> W0 W1 W2 (3 players marked on 549)
    crowd FROM INTO STATE LOG W0 W1 W2      -> STATE LOG W0 W1 W2 (3 players marked on enter)
    handin HAS OPEN W0 L0 W1 L1 W2 L2       -> STATE GBIT13 P0 W0 P1 W1 P2 W2

0x005b7010 (a3q0) and FUN_005b7e90 (a3q1) build the records every case starts from.
"""
# gaps-runs: 0x5b6ed0 0x5b6f20 0x5b6f90 0x5b6fa0 0x5b6fd0 0x5b7010 0x5b72b0 0x5b7340 0x5b73a0
# gaps-runs: 0x5b7400 0x5b74e0 0x5b7580 0x5b75d0 0x5b7620 0x5b76e0 0x5b7740 0x5b7970 0x5b7a00
# gaps-runs: 0x5b7a60 0x5b7c10 0x5b7cd0 0x5b7d40 0x5b7d70 0x5b7e90 0x543790 0x544300 0x544350
# gaps-runs: 0x544720 0x545200 0x545240 0x5452c0 0x545310 0x5537d0 0x540510
import random

import _quest_world as rig

A3Q0_INIT = 0x5B7010
A3Q1_INIT = 0x5B7E90
A3Q0, A3Q1, A3Q5, W_HRATLI, W_TOME, W_ACT2 = 0x0E, 0x0F, 0x13, 0x10, 0x11, 0x0F

A3Q0_HANDLERS = {
    0xA0: 0x5B6F20, 0xCC: 0x5B6ED0, 0xD4: 0x5B6FD0, 0xDC: 0x73EAA0,
    0xE0: 0x10, 0xE8: 0x5B6F90, 0xEC: 0x5B6FA0,
}
A3Q1_HANDLERS = {
    0xA0: 0x5B7400, 0xAC: 0x5B7620, 0xB0: 0x5B7970, 0xB4: 0x5B7A00,
    0xC4: 0x5B7B80, 0xC8: 0x5B7610, 0xCC: 0x5B7740, 0xD4: 0x5B7C10,
    0xD8: 0x5B7BC0, 0xDC: 0x73ECF0, 0xE0: 0x11, 0xE8: 0x5B7D70,
    0xEC: 0x5B72B0, 0xF0: 0x5B7CD0, 0x10: 0x13,
}

CAIN, ASHEARA, HRATLI, ALKOR, ORMUS, MESHIF, NATALYA = 245, 252, 253, 254, 255, 264, 297
TOME_NPCS = (ALKOR, ALKOR, ORMUS, MESHIF, ASHEARA, HRATLI, CAIN, NATALYA, 500)
HRATLI_NPCS = (HRATLI, HRATLI, ALKOR, 500)
HRATLI_SAID = ((HRATLI, 465), (HRATLI, 466), (HRATLI, 467), (ALKOR, 465))
TOME_SAID = ((ALKOR, 549), (ALKOR, 549), (ALKOR, 564), (ALKOR, 564), (ALKOR, 550), (ORMUS, 564))
TOME_CODE = int.from_bytes(b"bbb ", "little")
LEVELS = (1, 75, 76, 79, 80, 94)
CHAIN_STAND_IN = 0x5BB410

MUTANTS = {
    "a3q0 said 465/466": (0x5B6EFB, b"\x74\x07", b"\x74\x00"),
    "a3q0 talk sorc class 1": (0x5B6F64, b"\x83\xf8\x01", b"\x83\xf8\x02"),
    "a3q0 alert Hratli": (0x5B6FA3, b"\x81\xfa\xfd\x00\x00\x00", b"\x81\xfa\xfe\x00\x00\x00"),
    "a3q1 alert Alkor": (0x5B72B3, b"\x81\xfa\xfe\x00\x00\x00", b"\x81\xfa\xfd\x00\x00\x00"),
    "a3q1 told state 2/3": (0x5B73E4, b"\x83\xe8\x02", b"\x83\xe8\x03"),
    "a3q1 talk state < 4": (0x5B74B1, b"\x3c\x04", b"\x3c\x03"),
    "a3q1 hand_in act 2": (0x5B7531, b"\x3c\x02", b"\x3c\x03"),
    "a3q1 stat points 5": (0x5B75A5, b"\x6a\x05", b"\x6a\x04"),
    "a3q1 enter Lower Kurast": (0x5B7624, b"\x83\x7f\x18\x4f", b"\x83\x7f\x18\x50"),
    "a3q1 enter from Docks": (0x5B763F, b"\x83\xf8\x4b", b"\x83\xf8\x4c"),
    "a3q1 said Alkor 549": (0x5B7796, b"\x66\x3d\x25\x02", b"\x66\x3d\x26\x02"),
    "a3q1 said Alkor 564": (0x5B77F1, b"\x66\x3d\x34\x02", b"\x66\x3d\x35\x02"),
    "a3q1 picked_up state 4": (0x5B79BA, b"\xba\x04\x00\x00\x00", b"\xba\x03\x00\x00\x00"),
    "a3q1 dropped state 3": (0x5B7A2F, b"\xba\x03\x00\x00\x00", b"\xba\x02\x00\x00\x00"),
    "a3q1 join tome state 4": (0x5B7C61, b"\xc6\x46\x0c\x04", b"\xc6\x46\x0c\x03"),
    "a3q1 chain state == 5": (0x5B7CD3, b"\x80\x7e\x0c\x05", b"\x80\x7e\x0c\x04"),
    "a3q1 log act2 word 0xf": (0x5B7D7C, b"\x6a\x0f", b"\x6a\x0e"),
    "a3q1 log single player 3": (0x5B7E45, b"\x38\x41\x6a", b"\x38\x41\x6b"),
    "a3q1 log act 2": (0x5B7E77, b"\x3c\x02", b"\x3c\x03"),
}


def word(rng):
    """Quest word 0x11 flags biased toward the bits a3q1 reads."""
    value = 0
    for bit, chance in ((0, 0.2), (1, 0.2), (2, 0.25), (3, 0.25), (13, 0.25), (14, 0.2), (15, 0.1)):
        value |= (rng.random() < chance) << bit
    return value


def gen(count, seed):
    """Fixed cases once, then `count` random ones."""
    rng = random.Random(seed)
    yield "init"
    yield from (f"block {index}" for index in range(5))
    kinds = (
        "hratli_talk", "hratli_alert", "hratli_said", "hratli_join",
        "join", "chain", "talk", "talk", "alert", "log", "log",
        "take", "pickup", "drop", "enter", "enter",
        "said", "said", "closed", "told", "crowd", "handin", "handin",
    )
    flag = lambda chance: int(rng.random() < chance)
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind == "hratli_talk":
            yield f"hratli_talk {rng.choice(HRATLI_NPCS)} {rng.randrange(7)} {flag(0.4)}"
        elif kind == "hratli_alert":
            yield f"hratli_alert {rng.choice(HRATLI_NPCS)} {flag(0.4)}"
        elif kind == "hratli_said":
            npc, string = rng.choice(HRATLI_SAID)
            yield f"hratli_said {npc} {string} {flag(0.4)}"
        elif kind == "hratli_join":
            yield f"hratli_join {flag(0.5)}"
        elif kind == "join":
            yield f"join {word(rng)} {flag(0.35)}"
        elif kind == "chain":
            yield f"chain {rng.randrange(6)} {flag(0.75)}"
        elif kind == "talk":
            yield f"talk {rng.choice(TOME_NPCS)} {word(rng)} {rng.randrange(6)} {flag(0.8)} {flag(0.25)} {flag(0.35)}"
        elif kind == "alert":
            yield f"alert {rng.choice(TOME_NPCS)} {word(rng)} {rng.randrange(5)} {flag(0.35)}"
        elif kind == "log":
            yield f"log {flag(0.85)} {word(rng)} {rng.randrange(6)} {flag(0.8)} {flag(0.25)} {flag(0.25)} {flag(0.4)} {rng.choice((0, 0, 1, 2))} {flag(0.5)} {rng.choice((1, 75, 79))}"
        elif kind == "take":
            yield f"take {flag(0.8)} {rng.choice((0, 2))} {word(rng)} {rng.randrange(5)} {rng.randrange(4)}"
        elif kind == "pickup":
            yield f"pickup {flag(0.75)}"
        elif kind == "drop":
            yield f"drop {flag(0.75)} {flag(0.6)}"
        elif kind == "enter":
            yield f"enter {rng.choice((1, 75, 75, 79))} {rng.choice(LEVELS)} {word(rng)} {rng.randrange(5)} {rng.randrange(4)} {flag(0.8)} {flag(0.5)}"
        elif kind == "said":
            npc, string = rng.choice(TOME_SAID)
            yield f"said {npc} {string} {word(rng)} {rng.randrange(6)} {rng.randrange(4)} {flag(0.85)} {flag(0.6)} {flag(0.65)} {rng.choice((1, 75, 79))}"
        elif kind == "closed":
            yield f"closed {rng.choice((ALKOR, ALKOR, ORMUS))} {rng.randrange(7)} {flag(0.7)} {flag(0.75)}"
        elif kind == "told":
            yield f"told {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
        elif kind == "crowd":
            yield f"crowd {rng.choice((1, 75, 75, 79))} {rng.choice(LEVELS)} {rng.randrange(4)} {rng.randrange(3)} {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
        else:
            parts = []
            for index in range(3):
                parts.append(f"{word(rng)} {rng.choice((1, 75, 79))}")
            yield f"handin {flag(0.65)} {flag(0.85)} " + " ".join(parts)


class LamEsen(rig.World):
    """The world with a3q0, a3q1, a3q5 stand-in and tome item hooks."""

    def __init__(self, exe=None):
        """Set up three players, NPC, tome stand and hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc = e.alloc(0x100)
        self.stand = e.alloc(0x100)
        e.hook(0x6427F0, lambda e: 2 if 75 <= e.arg(0) <= 102 else 0, 1)
        self.logged("line", 0x6612F0, 3)
        self.logged("npc", 0x545780, 1)
        self.logged("news", 0x544190, 1, "EDX")
        self.logged("take", 0x544160, 1, "EDX")
        self.logged("stat", 0x6272B0, 4)
        self.logged("complete_evt", 0x5458E0, 0, "ECX", "EDX")
        self.logged("drop", 0x559A30, 5, answer=1)
        self.logged("mode", 0x624690, 2)
        self.logged("chain", CHAIN_STAND_IN, 0, answer=1)

    def carried(self, unit, code):
        """Extend _quest_world.carried with Lam Esen's Tome ('bbb ')."""
        if code == TOME_CODE:
            return 0x7000 if self.units[unit].items.get("bbb") else 0
        return super().carried(unit, code)

    def start(self):
        """Create fresh a3q0, a3q1 and a3q5 (chain stand-in) records."""
        self.reset()
        self.put(self.game + 0x6D, 0)
        self.put(self.game + 0x6A, 3)
        for player in self.players:
            player.party = -1
            player.level = 75
            player.items = {}
        self.set_parties()
        a3q0 = self.record(A3Q0, A3Q0_INIT)
        a3q1 = self.record(A3Q1, A3Q1_INIT)
        a3q5, _ = self.record(A3Q5)
        self.e.w32(a3q5 + 0xF0, CHAIN_STAND_IN)
        return a3q0, a3q1


def lines(world):
    """Messages FUN_00543790 listed: count, then (string, is_greeting) pairs."""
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
        for offset, expected in A3Q0_HANDLERS.items():
            if e.r32(rec0 + offset) != expected:
                raise rig.Unexpected(f"a3q0 +{offset:#x} is {e.r32(rec0 + offset):#x}")
        for offset, expected in A3Q1_HANDLERS.items():
            if e.r32(rec1 + offset) != expected:
                raise rig.Unexpected(f"a3q1 +{offset:#x} is {e.r32(rec1 + offset):#x}")
        e.w32(event + 0x20, 0xEE)
        log_ret = e.call(0x5B6F90, 0, lead.buffer, event + 0x20, ecx=rec0, edx=lead.unit, require_return=True) & 0xFF
        return state1() + [byte(rec1 + 0xD), e.r32(rec1 + 0x10), e.r32(rec1 + 0xE0), e.r32(rec0 + 0xE0), log_ret]
    if kind == "block":
        return world.talk_block(rec1, f[0])
    if kind == "hratli_talk":
        npc, cls, flags = f
        world.word(lead, W_HRATLI, flags)
        e.w32(lead.unit + 4, cls)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x5B6F20, ecx=rec0, edx=event, require_return=True)
        return lines(world)
    if kind == "hratli_alert":
        npc, flags = f
        world.word(lead, W_HRATLI, flags)
        return [e.call(0x5B6FA0, lead.unit, lead.buffer, 0, ecx=rec0, edx=npc, require_return=True) & 0xFF]
    if kind == "hratli_said":
        npc, string, flags = f
        world.word(lead, W_HRATLI, flags)
        world.put(event + 0x14, npc, 2)
        world.put(event + 0x18, string, 2)
        e.call(0x5B6ED0, ecx=rec0, edx=event, require_return=True)
        return [world.word(lead, W_HRATLI), (world.flags_word(world.game_bytes, W_HRATLI) >> 13) & 1]
    if kind == "hratli_join":
        world.word(lead, W_HRATLI, f[0])
        e.call(0x5B6FD0, ecx=rec0, edx=event, require_return=True)
        return [(world.flags_word(world.game_bytes, W_HRATLI) >> 13) & 1]
    if kind == "join":
        flags, has_tome = f
        world.word(lead, W_TOME, flags)
        lead.items = {"bbb": has_tome}
        e.call(0x5B7C10, ecx=rec1, edx=event, require_return=True)
        in_list = int(world.listed(data1 + 0x1C, lead))
        gbit13 = (world.flags_word(world.game_bytes, W_TOME) >> 13) & 1
        return state1() + [e.r32(data1 + 8), int(e.r32(data1 + 0x18) == 2), byte(data1 + 2), in_list, gbit13]
    if kind == "chain":
        put_state1(f[0], 0, f[1])
        e.call(0x5B7CD0, ecx=rec1, require_return=True)
        return [byte(rec1 + 0xC), world.count("chain")]
    if kind == "talk":
        npc, flags, quest_state, is_open, has_tome, rewarded = f
        world.word(lead, W_TOME, flags)
        put_state1(quest_state, 0, is_open)
        lead.items = {"bbb": has_tome}
        if rewarded:
            world.enlist(rec1 + 0x1C, lead)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x5B7400, ecx=rec1, edx=event, require_return=True)
        return lines(world)
    if kind == "alert":
        npc, flags, quest_state, has_tome = f
        world.word(lead, W_TOME, flags)
        put_state1(quest_state, 0, 1)
        lead.items = {"bbb": has_tome}
        return [e.call(0x5B72B0, lead.unit, lead.buffer, 0, ecx=rec1, edx=npc, require_return=True) & 0xFF]
    if kind == "log":
        a2done, flags, quest_state, is_open, has_tome, partner_tome, held, holders, sp, lvl = f
        world.word(lead, W_ACT2, a2done)
        world.word(lead, W_TOME, flags)
        put_state1(quest_state, 0, is_open)
        lead.items = {"bbb": has_tome}
        lead.level = lvl
        world.put(data1 + 2, held)
        e.w32(data1 + 8, holders)
        world.put(world.game + 0x6A, 3 if sp else 1)
        if partner_tome:
            lead.party = world.players[1].party = 1
            world.players[1].items = {"bbb": 1}
            world.set_parties()
        e.w32(event + 0x20, 0xEE)
        e.call(0x5B7D70, 0, lead.buffer, event + 0x20, ecx=rec1, edx=lead.unit, require_return=True)
        return [byte(event + 0x20)]
    if kind == "take":
        is_open, stand_mode, flags, quest_state, log = f
        put_state1(quest_state, log, is_open)
        world.word(lead, W_TOME, flags)
        e.w32(world.stand + 0x10, stand_mode)
        e.w32(world.stand + 0xC, 55)
        e.w32(data1 + 0x18, stand_mode)
        take_evt = world.operate(lead, world.stand, {8: lead.unit})
        e.call(0x5B7A60, ecx=take_evt, require_return=True)
        dropped = int(world.count("drop") > 0)
        return [dropped, int(e.r32(data1 + 0x18) == 2), byte(data1 + 2), e.r32(data1 + 8)] + state1() + [int(world.count("news") > 0)]
    if kind == "pickup":
        put_state1(1, 0, f[0])
        e.call(0x5B7970, ecx=rec1, edx=event, require_return=True)
        return state1() + [int(world.count("news") > 0), int(world.listed(data1 + 0x1C, lead))]
    if kind == "drop":
        is_open, was_holder = f
        put_state1(4, 2, is_open)
        if was_holder:
            world.enlist(data1 + 0x1C, lead)
        e.call(0x5B7A00, ecx=rec1, edx=event, require_return=True)
        return state1() + [int(world.count("news") > 0), int(world.listed(data1 + 0x1C, lead))]
    if kind == "enter":
        came, into, flags, quest_state, log, is_open, was_rew = f
        world.word(lead, W_TOME, flags)
        put_state1(quest_state, log, is_open)
        if was_rew:
            world.enlist(rec1 + 0x1C, lead)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x5B7620, ecx=rec1, edx=event, require_return=True)
        return state1() + [int(world.count("news") > 0), int(world.listed(rec1 + 0x1C, lead)), world.word(lead, W_TOME)]
    if kind == "said":
        npc, string, flags, quest_state, log, is_open, has_tome, first, lvl = f
        world.word(lead, W_TOME, flags)
        put_state1(quest_state, log, is_open)
        lead.items = {"bbb": has_tome}
        lead.level = lvl
        world.put(data1, first)
        world.put(event + 0x14, npc, 2)
        world.put(event + 0x18, string, 2)
        e.call(0x5B7740, ecx=rec1, edx=event, require_return=True)
        took = int(world.count("take") > 0)
        pts = sum(entry[3] for entry in world.log if entry[0] == "stat" and entry[1] == lead.unit)
        gbit13 = (world.flags_word(world.game_bytes, W_TOME) >> 13) & 1
        return state1() + [took, pts, byte(data1), int(world.listed(rec1 + 0x1C, lead)), world.count("chain"), gbit13, world.word(lead, W_TOME)]
    if kind == "closed":
        npc, cls, flourish, match = f
        e.w32(world.npc + 4, npc)
        e.w32(lead.unit + 4, cls)
        world.put(data1 + 0xC, flourish)
        e.w32(data1 + 0x10, lead.guid if match else lead.guid + 99)
        e.call(0x5B76E0, ecx=rec1, edx=event, require_return=True)
        played = int(any(entry[0] == "sound" and entry[2] == 0x43 for entry in world.log))
        return [played, byte(data1 + 0xC)]
    if kind == "told":
        for player, flags in zip(world.players, f):
            world.word(player, W_TOME, flags)
        put_state1(1, 0, 1)
        world.put(event + 0x14, ALKOR, 2)
        world.put(event + 0x18, 549, 2)
        e.call(0x5B7740, ecx=rec1, edx=event, require_return=True)
        return [world.word(player, W_TOME) for player in world.players]
    if kind == "crowd":
        came, into, quest_state, log, *words = f
        for player, flags in zip(world.players, words):
            world.word(player, W_TOME, flags)
        put_state1(quest_state, log, 1)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x5B7620, ecx=rec1, edx=event, require_return=True)
        return state1() + [world.word(player, W_TOME) for player in world.players]
    has_tome, is_open = f[0], f[1]
    put_state1(4, 2, is_open)
    lead.items = {"bbb": has_tome}
    for index in range(3):
        flags, lvl = f[2 + 2 * index : 4 + 2 * index]
        world.word(world.players[index], W_TOME, flags)
        world.players[index].level = lvl
    world.put(data1, 1)
    world.put(event + 0x14, ALKOR, 2)
    world.put(event + 0x18, 564, 2)
    e.call(0x5B7740, ecx=rec1, edx=event, require_return=True)
    gbit13 = (world.flags_word(world.game_bytes, W_TOME) >> 13) & 1
    out = [byte(rec1 + 0xC), gbit13]
    for player in world.players:
        pts = sum(entry[3] for entry in world.log if entry[0] == "stat" and entry[1] == player.unit)
        out += [pts, world.word(player, W_TOME)]
    return out


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = LamEsen(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_lam_esen_steps.py", gen, answers, MUTANTS)
