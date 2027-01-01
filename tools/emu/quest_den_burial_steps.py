#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Den of Evil (a1q1) and Sisters' Burial Grounds (a1q2) against game.exe 1.14d.

    uv run python quest_den_burial_steps.py --exe /path/to/Game.exe --mutation-check
    uv run python quest_den_burial_steps.py --exe /path/to/Game.exe gen 3000 1 > /tmp/den_burial.txt
    uv run python quest_den_burial_steps.py --exe /path/to/Game.exe game /tmp/den_burial.txt | tr -d '\\r' > /tmp/den_burial_game.txt
    uv run python quest_den_burial_steps.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/quest_den_burial_steps_cases.inc

A case line, all numbers; W is the 16 flags of quest word 1 (Den of Evil) or
2 (Sisters' Burial Grounds):

    den_init                                        -> STATE LOG BASE NEXT WORD RESPEC_WORD
    burial_init                                     -> STATE LOG BASE NEXT WORD
    den_block I                                     -> COUNT, then NPC STRING GREET each
    burial_block I                                  -> COUNT, then NPC STRING GREET each
    den_join W                                      -> STATE LOG ACTIVE
    burial_join W                                   -> STATE LOG OPEN
    den_chain STATE ACTIVE                          -> STATE PASSED_ON
    burial_chain STATE OPEN                         -> STATE PASSED_ON
    den_talk NPC W STATE ACTIVE REWARDED            -> COUNT, then STRING GREET each
    burial_talk NPC W STATE OPEN REWARDED           -> COUNT, then STRING GREET each
    den_alert NPC W STATE ACTIVE                    -> SHOWN
    burial_alert NPC W STATE OPEN                   -> SHOWN
    den_said NPC STR W STATE LOG ACTIVE             -> STATE LOG TOLD SKILLPT CHAIN W1 W41 REWARDED
    burial_said NPC STR W STATE LOG OPEN            -> STATE LOG PENDING HIRELING CHAIN W2 REWARDED
    den_closed NPC TOLD CLOSING LOG                 -> LOG TOLD CLOSING NEWS
    burial_closed NPC PENDING CLOSING LOG W0 W1 W2  -> LOG PENDING CLOSING NEWS W0 W1 W2
    den_level FROM INTO W STATE LOG ACTIVE REWARDED -> STATE LOG CLOSING NEWS REWARDED W
    burial_level FROM INTO W STATE LOG OPEN REWARDED -> STATE LOG NEWS REWARDED W
    den_told W0 W1 W2                               -> W0 W1 W2
    burial_told W0 W1 W2                            -> W0 W1 W2
    den_crowd FROM INTO STATE LOG ACTIVE W0 W1 W2   -> STATE LOG W0 W1 W2
    burial_crowd FROM INTO STATE LOG OPEN W0 W1 W2  -> STATE LOG W0 W1 W2
    den_killed ACTIVE STATE LOG TOTAL DEAD POP TOTAL_ROOMS KILLER W0 L0 P0 W1 L1 P1 W2 L2 P2
                                                    -> STATE LOG CLOSING REMAINING TIMER_FIRED TIMER_LOG GAME_BIT13 W0 W1 W2 VOICE_MASK NEWS
    burial_killed OPEN LOG W0 POS0 P0 W1 POS1 P1 W2 POS2 P2
                                                    -> STATE LOG CLOSING TIMER_LOG GAME_BIT13 W0 W1 W2 VOICE_MASK
    den_left P_PART P_REW                           -> P_PART_LEFT P_REW_LEFT
    burial_left P_REW                               -> P_REW_LEFT
    den_log_filter W                                -> SENT
    burial_log_filter W                             -> SENT

FUN_00590720 (a1q1) and FUN_00591210 (a1q2) build the records every case starts
from on a 3-player _quest_world.World.
"""
# gaps-runs: 0x540510 0x543640 0x543790 0x544300 0x544350 0x545200 0x545240 0x545290
# gaps-runs: 0x5452c0 0x545300 0x545310 0x5455f0 0x5537d0 0x58fbe0 0x58fdd0 0x58ff90
# gaps-runs: 0x590080 0x5901e0 0x590260 0x590470 0x5905b0 0x590620 0x590720 0x590830
# gaps-runs: 0x590980 0x590b10 0x590c40 0x590ec0 0x590fa0 0x591080 0x5910f0 0x591210
import random

import _quest_world as rig

A1Q1, A1Q2, A1Q4 = 1, 2, 4
A1Q1_INIT, A1Q2_INIT = 0x590720, 0x591210
RESPEC = 0x29
AKARA, KASHYA, CHARSI, GHEED, WARRIV = 148, 150, 154, 147, 155
DEN_LEVEL, BURIAL_LEVEL, TOWN_LEVEL = 8, 17, 1
NPCS = (AKARA, KASHYA, CHARSI, GHEED, WARRIV, 200)
DEN_SAID = ((AKARA, 64), (AKARA, 64), (AKARA, 76), (AKARA, 76), (AKARA, 71), (KASHYA, 64), (KASHYA, 76))
BURIAL_SAID = ((KASHYA, 81), (KASHYA, 81), (KASHYA, 92), (KASHYA, 92), (KASHYA, 87), (AKARA, 81), (AKARA, 92))
LEVELS = (1, 2, 3, 8, 17, 40)
CHAIN_STAND_IN = 0x5883E0

MUTANTS = {
    "a1q1 talk_closed told flag": (0x58FC5B, b"\x38\x97\x86\x00\x00\x00", b"\x38\x97\x85\x00\x00\x00"),
    "a1q1 mark log==1 -> bit 3": (0x58FCEE, b"\x80\x78\x0b\x01", b"\x80\x78\x0b\x02"),
    "a1q1 said Akara NPC": (0x58FDD9, b"\x66\x81\x7b\x14\x94\x00", b"\x66\x81\x7b\x14\x96\x00"),
    "a1q1 said 64": (0x58FE0D, b"\x66\x3d\x40\x00", b"\x66\x3d\x41\x00"),
    "a1q1 said 76": (0x58FE59, b"\x66\x3d\x4c\x00", b"\x66\x3d\x4d\x00"),
    "a1q1 said respec bit 13": (0x58FF2B, b"\x6a\x0d", b"\x6a\x0c"),
    "a1q1 talk rewarded block 4": (0x590025, b"\x6a\x04", b"\x6a\x03"),
    "a1q1 talk active gate": (0x590049, b"\x80\x7e\x09\x00", b"\x80\x7e\x09\x02"),
    "a1q1 killed active gate": (0x59026A, b"\x80\x7f\x09\x00", b"\x80\x7f\x09\x02"),
    "a1q1 killed remaining <= 5": (0x5903FA, b"\xba\x05\x00\x00\x00", b"\xba\x04\x00\x00\x00"),
    "a1q1 timer state == 4": (0x590232, b"\x80\x79\x0c\x04", b"\x80\x79\x0c\x03"),
    "a1q1 enter Den level 8": (0x590475, b"\x83\x7f\x18\x08", b"\x83\x7f\x18\x09"),
    "a1q1 left_town state == 2": (0x59050F, b"\x80\x7e\x0c\x02", b"\x80\x7e\x0c\x03"),
    "a1q1 alert Akara NPC": (0x5905B3, b"\x81\xfa\x94\x00\x00\x00", b"\x81\xfa\x96\x00\x00\x00"),
    "a1q1 alert active gate": (0x5905D6, b"\x80\x7e\x09\x01", b"\x80\x7e\x09\x02"),
    "a1q1 chain state == 5": (0x590623, b"\x80\x7e\x0c\x05", b"\x80\x7e\x0c\x04"),
    "a1q1 join bit 4": (0x5906CD, b"\x6a\x04", b"\x6a\x05"),
    "a1q2 closed Kashya NPC": (0x59092A, b"\x66\x81\x78\x04\x96\x00", b"\x66\x81\x78\x04\x94\x00"),
    "a1q2 said 81": (0x5909BD, b"\x66\x3d\x51\x00", b"\x66\x3d\x52\x00"),
    "a1q2 said 92": (0x590A06, b"\x66\x3d\x5c\x00", b"\x66\x3d\x5d\x00"),
    "a1q2 talk rewarded block 4": (0x590BA2, b"\x6a\x04", b"\x6a\x03"),
    "a1q2 timer log 3": (0x590BFB, b"\xba\x03\x00\x00\x00", b"\xba\x02\x00\x00\x00"),
    "a1q2 enter Burial 0x11": (0x590FA5, b"\x83\x7f\x18\x11", b"\x83\x7f\x18\x12"),
    "a1q2 enter from town 1": (0x590FFF, b"\x83\xfb\x01", b"\x83\xfb\x02"),
    "a1q2 alert Kashya NPC": (0x591083, b"\x81\xfa\x96\x00\x00\x00", b"\x81\xfa\x94\x00\x00\x00"),
    "a1q2 chain state == 5": (0x591118, b"\x3c\x05", b"\x3c\x04"),
    "a1q2 join bit 4": (0x5911BD, b"\x6a\x04", b"\x6a\x05"),
}


def word(rng):
    """A quest word biased toward the bits a1q1 and a1q2 care about."""
    out = 0
    for bit in (0, 1, 2, 3, 4, 5, 13, 14, 15):
        if rng.random() < 0.28:
            out |= 1 << bit
    return out


def gen(count, seed):
    """A repeatable mix covering every Den and Burial command."""
    rng = random.Random(seed)
    yield "den_init"
    yield "burial_init"
    for index in range(5):
        yield f"den_block {index}"
    for index in range(5):
        yield f"burial_block {index}"
    kinds = (
        "den_join", "burial_join",
        "den_chain", "burial_chain",
        "den_talk", "den_talk", "burial_talk", "burial_talk",
        "den_alert", "burial_alert",
        "den_said", "den_said", "burial_said", "burial_said",
        "den_closed", "burial_closed",
        "den_level", "den_level", "burial_level", "burial_level",
        "den_told", "burial_told",
        "den_crowd", "burial_crowd",
        "den_killed", "den_killed", "burial_killed", "burial_killed",
        "den_left", "burial_left",
        "den_log_filter", "burial_log_filter",
    )
    flag = lambda chance: int(rng.random() < chance)
    for number in range(count):
        kind = kinds[number % len(kinds)]
        if kind in ("den_join", "burial_join", "den_log_filter", "burial_log_filter"):
            yield f"{kind} {word(rng)}"
        elif kind in ("den_chain", "burial_chain"):
            yield f"{kind} {rng.randrange(6)} {flag(0.75)}"
        elif kind in ("den_talk", "burial_talk"):
            yield f"{kind} {rng.choice(NPCS)} {word(rng)} {rng.randrange(6)} {flag(0.8)} {flag(0.3)}"
        elif kind in ("den_alert", "burial_alert"):
            yield f"{kind} {rng.choice(NPCS)} {word(rng)} {rng.randrange(6)} {flag(0.8)}"
        elif kind == "den_said":
            npc, string = rng.choice(DEN_SAID)
            yield f"den_said {npc} {string} {word(rng)} {rng.randrange(6)} {rng.randrange(6)} {flag(0.85)}"
        elif kind == "burial_said":
            npc, string = rng.choice(BURIAL_SAID)
            yield f"burial_said {npc} {string} {word(rng)} {rng.randrange(6)} {rng.randrange(5)} {flag(0.85)}"
        elif kind == "den_closed":
            yield f"den_closed {rng.choice((AKARA, AKARA, KASHYA))} {flag(0.6)} {flag(0.7)} {rng.randrange(6)}"
        elif kind == "burial_closed":
            yield (
                f"burial_closed {rng.choice((KASHYA, KASHYA, AKARA))} {flag(0.6)} {flag(0.7)} {rng.randrange(5)} "
                f"{word(rng)} {word(rng)} {word(rng)}"
            )
        elif kind in ("den_level", "burial_level"):
            yield (
                f"{kind} {rng.choice((1, 1, 2, 8, 17))} {rng.choice(LEVELS)} {word(rng)} "
                f"{rng.randrange(6)} {rng.randrange(5)} {flag(0.85)} {flag(0.35)}"
            )
        elif kind in ("den_told", "burial_told"):
            yield f"{kind} {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
        elif kind == "den_crowd":
            yield (
                f"den_crowd {rng.choice((1, 1, 2, 8))} {rng.choice((1, 2, 8, 17))} {rng.randrange(5)} "
                f"{rng.randrange(5)} {flag(0.85)} {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
            )
        elif kind == "burial_crowd":
            yield (
                f"burial_crowd {rng.choice((1, 1, 3, 17))} {rng.choice((1, 3, 17, 8))} {rng.randrange(5)} "
                f"{rng.randrange(5)} {flag(0.85)} {word(rng) & 0xFFFC} {word(rng)} {word(rng)}"
            )
        elif kind == "den_killed":
            total = rng.choice((6, 7, 10))
            dead = rng.choice((total, total, total - 1, total - 4, total - 5, total - 6, 0))
            total_rooms = rng.choice((3, 4))
            populated = rng.choice((total_rooms, total_rooms, total_rooms - 1))
            killer = rng.choice((-1, 0, 1, 2))
            parts = [f"{word(rng)} {rng.choice((1, 8, 40))} {rng.choice((-1, 0, 0, 1))}" for _ in range(3)]
            yield f"den_killed {flag(0.85)} {rng.randrange(5)} {rng.randrange(6)} {total} {dead} {populated} {total_rooms} {killer} " + " ".join(parts)
        elif kind == "burial_killed":
            parts = []
            for index in range(3):
                pos = rng.choice((2, 3, 4) if index == 0 else (0, 1, 2, 3, 4))
                parts.append(f"{word(rng)} {pos} {rng.choice((-1, 0, 0, 1))}")
            yield f"burial_killed {flag(0.85)} {rng.randrange(5)} " + " ".join(parts)
        elif kind == "den_left":
            yield f"den_left {flag(0.6)} {flag(0.6)}"
        else:
            yield f"burial_left {flag(0.6)}"


class DenBurial(rig.World):
    """The world with a1q1, a1q2, a1q4 (chain stand-in), Den level record, and room adjacency."""

    def __init__(self, exe=None):
        """Set up three players, monster unit, fake Den level record, and hooks."""
        super().__init__(3, exe)
        e = self.e
        self.npc = e.alloc(0x100)
        self.monster = e.alloc(0x100)
        self.den_level_rec = e.alloc(0x300)
        self.den_room = e.alloc(0x40)
        self.boss_room = e.alloc(0x40)
        self.adj_room = e.alloc(0x40)
        self.far_room = e.alloc(0x40)
        self.town_a1_room = e.alloc(0x40)
        self.town_a2_room = e.alloc(0x40)
        self.adj_buf = e.alloc(4)
        e.w32(self.adj_buf, self.boss_room)
        self.monster_place = rig.Player(self, 100)
        self.monster_place.room = self.boss_room
        self.units[self.monster] = self.monster_place
        self.rooms[self.den_room] = type("RoomInfo", (), {"level": DEN_LEVEL})()
        self.rooms[self.boss_room] = type("RoomInfo", (), {"level": BURIAL_LEVEL})()
        self.rooms[self.adj_room] = type("RoomInfo", (), {"level": BURIAL_LEVEL})()
        self.rooms[self.far_room] = type("RoomInfo", (), {"level": BURIAL_LEVEL})()
        self.rooms[self.town_a1_room] = type("RoomInfo", (), {"level": TOWN_LEVEL})()
        self.rooms[self.town_a2_room] = type("RoomInfo", (), {"level": 40})()
        self.total_rooms = 4
        self.timer_cb = 0
        self.timer_ticks = 0
        self.monster_guid = 0x55
        e.w32(self.monster + 0xC, self.monster_guid)
        e.hook(0x547BB0, lambda e: self.den_level_rec if e.mu.reg_read(rig.emu.UC_X86_REG_EDX) == DEN_LEVEL else 0, 0)
        e.hook(0x61ABF0, lambda e: self.total_rooms, 1)
        e.hook(0x6427F0, lambda e: 0 if e.arg(0) < 40 else 1, 1)
        e.hook(0x619790, self.near_rooms, 3)
        e.hook(0x552F60, self.find_unit, 1)
        e.hook(0x543F10, self.set_timer, 1)
        e.hook(0x545760, lambda e: 0, 0)
        self.logged("line", 0x6612F0, 3)
        self.logged("npc", 0x545780, 1)
        self.logged("news", 0x544190, 1, "EDX")
        self.logged("news_direct", 0x545920, 1, "ECX")
        self.logged("skillpt", 0x6272B0, 4)
        self.logged("hireling", 0x579180, 1)
        self.logged("chain", CHAIN_STAND_IN, 0, answer=1)

    def find_unit(self, e):
        """FUN_00552f60(game, type, guid): look up players (0) or Blood Raven (1)."""
        kind = self.reg("EDX")
        guid = e.arg(0)
        if kind == 0:
            for player in self.players:
                if player.guid == guid:
                    return player.unit
            return 0
        if kind == 1 and guid == self.monster_guid:
            return self.monster
        return 0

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

    def set_timer(self, e):
        """FUN_00543f10(record, callback, ticks): capture callback for replay."""
        self.timer_cb = self.reg("EDX")
        self.timer_ticks = e.arg(0)
        return 0

    def start(self):
        """Create fresh a1q1, a1q2, and a1q4 (chain stand-in) records."""
        self.reset()
        self.timer_cb = 0
        self.timer_ticks = 0
        self.put(self.game + 0x6D, 0)
        self.put(self.game + 0x6A, 3)
        self.e.mu.mem_write(self.den_level_rec, bytes(0x300))
        for player in self.players:
            player.party = -1
            player.level = TOWN_LEVEL
            player.room = self.town_a1_room
        self.set_parties()
        a1q1 = self.record(A1Q1, A1Q1_INIT)
        a1q2 = self.record(A1Q2, A1Q2_INIT)
        a1q4, _ = self.record(A1Q4)
        self.e.w32(a1q4 + 0xF0, CHAIN_STAND_IN)
        return a1q1, a1q2


def lines(world):
    """The messages FUN_00543790 listed: count, then (string, is_greeting) pairs."""
    said = [line for line in world.log if line[0] == "line"]
    return [len(said)] + [value for _, _, string, kind in said for value in (string, int(kind != 2))]


def answer(world, case):
    """One case run on game.exe."""
    e = world.e
    kind, *rest = case.split()
    f = list(map(int, rest))
    (rec1, data1), (rec2, data2) = world.start()
    lead = world.players[0]
    event = world.operate(lead, world.npc, {8: world.npc, 0xC: lead.unit})
    byte = world.byte

    def put_rec(rec, state, log, is_open):
        world.put(rec + 0xC, state)
        world.put(rec + 0xB, log)
        world.put(rec + 9, is_open)

    if kind == "den_init":
        return [byte(rec1 + 0xC), byte(rec1 + 0xB), byte(rec1 + 0xD), e.r32(rec1 + 0x10), e.r32(rec1 + 0xE0), e.r32(rec1 + 0xE4)]
    if kind == "burial_init":
        return [byte(rec2 + 0xC), byte(rec2 + 0xB), byte(rec2 + 0xD), e.r32(rec2 + 0x10), e.r32(rec2 + 0xE0)]
    if kind == "den_block":
        return world.talk_block(rec1, f[0])
    if kind == "burial_block":
        return world.talk_block(rec2, f[0])
    if kind == "den_join":
        world.word(lead, A1Q1, f[0])
        is_open = int(not (f[0] & ((1 << 0) | (1 << 15))))
        world.put(rec1 + 9, is_open)
        e.call(e.r32(rec1 + 0xD4), ecx=rec1, edx=event, require_return=True)
        return [byte(rec1 + 0xC), byte(rec1 + 0xB), byte(rec1 + 9)]
    if kind == "burial_join":
        world.word(lead, A1Q2, f[0])
        is_open = int(not (f[0] & ((1 << 0) | (1 << 15))))
        world.put(rec2 + 9, is_open)
        e.call(e.r32(rec2 + 0xD4), ecx=rec2, edx=event, require_return=True)
        return [byte(rec2 + 0xC), byte(rec2 + 0xB), byte(rec2 + 9)]
    if kind == "den_chain":
        put_rec(rec1, f[0], 0, f[1])
        put_rec(rec2, 0, 0, 1)
        e.call(0x590620, ecx=rec1, require_return=True)
        return [byte(rec1 + 0xC), int(byte(rec2 + 0xC) == 1)]
    if kind == "burial_chain":
        put_rec(rec2, f[0], 0, f[1])
        e.call(0x5910F0, ecx=rec2, require_return=True)
        return [byte(rec2 + 0xC), world.count("chain")]
    if kind == "den_talk":
        npc, flags, state, is_open, rew = f
        world.word(lead, A1Q1, flags)
        put_rec(rec1, state, 0, is_open)
        if rew:
            world.enlist(rec1 + 0x1C, lead)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x58FF90, ecx=rec1, edx=event, require_return=True)
        return lines(world)
    if kind == "burial_talk":
        npc, flags, state, is_open, rew = f
        world.word(lead, A1Q2, flags)
        put_rec(rec2, state, 0, is_open)
        if rew:
            world.enlist(rec2 + 0x1C, lead)
        e.w32(world.npc + 4, npc)
        e.w32(event + 0x14, 0x7200)
        e.call(0x590B10, ecx=rec2, edx=event, require_return=True)
        return lines(world)
    if kind == "den_alert":
        npc, flags, state, is_open = f
        world.word(lead, A1Q1, flags)
        put_rec(rec1, state, 0, is_open)
        return [e.call(0x5905B0, lead.unit, lead.buffer, 0, ecx=rec1, edx=npc, require_return=True) & 0xFF]
    if kind == "burial_alert":
        npc, flags, state, is_open = f
        world.word(lead, A1Q2, flags)
        put_rec(rec2, state, 0, is_open)
        return [e.call(0x591080, lead.unit, lead.buffer, 0, ecx=rec2, edx=npc, require_return=True) & 0xFF]
    if kind == "den_said":
        npc, string, flags, state, log, is_open = f
        world.word(lead, A1Q1, flags)
        put_rec(rec1, state, log, is_open)
        put_rec(rec2, 0, 0, 1)
        world.put(event + 0x14, npc, 2)
        world.put(event + 0x18, string, 2)
        e.call(0x58FDD0, ecx=rec1, edx=event, require_return=True)
        skillpt = int(any(line[0] == "skillpt" and line[2] == 5 and line[3] == 1 for line in world.log))
        return [
            byte(rec1 + 0xC), byte(rec1 + 0xB), byte(data1 + 0x86), skillpt,
            int(byte(rec2 + 0xC) == 1), world.word(lead, A1Q1), world.word(lead, RESPEC),
            int(world.listed(rec1 + 0x1C, lead)),
        ]
    if kind == "burial_said":
        npc, string, flags, state, log, is_open = f
        world.word(lead, A1Q2, flags)
        put_rec(rec2, state, log, is_open)
        world.put(event + 0x14, npc, 2)
        world.put(event + 0x18, string, 2)
        e.call(0x590980, ecx=rec2, edx=event, require_return=True)
        return [
            byte(rec2 + 0xC), byte(rec2 + 0xB), byte(data2 + 3),
            int(world.count("hireling") > 0), world.count("chain"),
            world.word(lead, A1Q2), int(world.listed(rec2 + 0x1C, lead)),
        ]
    if kind == "den_closed":
        npc, told, closing, log = f
        e.w32(world.npc + 4, npc)
        world.put(data1 + 0x86, told)
        if not closing:
            e.w32(rec1 + 0xA8, 0)
        world.put(rec1 + 0xB, log)
        cb = e.r32(rec1 + 0xA8)
        if cb:
            e.call(cb, ecx=rec1, edx=event, require_return=True)
        return [byte(rec1 + 0xB), byte(data1 + 0x86), int(e.r32(rec1 + 0xA8) != 0), int(world.count("news") > 0)]
    if kind == "burial_closed":
        npc, pending, closing, log, *words = f
        e.w32(world.npc + 4, npc)
        world.put(data2 + 3, pending)
        if not closing:
            e.w32(rec2 + 0xA8, 0)
        world.put(rec2 + 0xB, log)
        for player, flags in zip(world.players, words):
            world.word(player, A1Q2, flags)
        cb = e.r32(rec2 + 0xA8)
        if cb:
            e.call(cb, ecx=rec2, edx=event, require_return=True)
        return [
            byte(rec2 + 0xB), byte(data2 + 3), int(e.r32(rec2 + 0xA8) != 0),
            int(world.count("news") > 0), *(world.word(p, A1Q2) for p in world.players),
        ]
    if kind == "den_level":
        came, into, flags, state, log, is_open, rew = f
        world.word(lead, A1Q1, flags)
        put_rec(rec1, state, log, is_open)
        if rew:
            world.enlist(rec1 + 0x1C, lead)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x590470, ecx=rec1, edx=event, require_return=True)
        return [
            byte(rec1 + 0xC), byte(rec1 + 0xB), int(e.r32(rec1 + 0xA8) != 0),
            int(world.count("news") > 0), int(world.listed(rec1 + 0x1C, lead)), world.word(lead, A1Q1),
        ]
    if kind == "burial_level":
        came, into, flags, state, log, is_open, rew = f
        world.word(lead, A1Q2, flags)
        put_rec(rec2, state, log, is_open)
        if rew:
            world.enlist(rec2 + 0x1C, lead)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x590FA0, ecx=rec2, edx=event, require_return=True)
        return [
            byte(rec2 + 0xC), byte(rec2 + 0xB), int(world.count("news") > 0),
            int(world.listed(rec2 + 0x1C, lead)), world.word(lead, A1Q2),
        ]
    if kind == "den_told":
        for player, flags in zip(world.players, f):
            world.word(player, A1Q1, flags)
        put_rec(rec1, 1, 0, 1)
        world.put(event + 0x14, AKARA, 2)
        world.put(event + 0x18, 64, 2)
        e.call(0x58FDD0, ecx=rec1, edx=event, require_return=True)
        return [world.word(p, A1Q1) for p in world.players]
    if kind == "burial_told":
        for player, flags in zip(world.players, f):
            world.word(player, A1Q2, flags)
        put_rec(rec2, 1, 0, 1)
        world.put(event + 0x14, KASHYA, 2)
        world.put(event + 0x18, 81, 2)
        e.call(0x590980, ecx=rec2, edx=event, require_return=True)
        return [world.word(p, A1Q2) for p in world.players]
    if kind == "den_crowd":
        came, into, state, log, is_open, *words = f
        for player, flags in zip(world.players, words):
            world.word(player, A1Q1, flags)
        put_rec(rec1, state, log, is_open)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x590470, ecx=rec1, edx=event, require_return=True)
        return [byte(rec1 + 0xC), byte(rec1 + 0xB), *(world.word(p, A1Q1) for p in world.players)]
    if kind == "burial_crowd":
        came, into, state, log, is_open, *words = f
        for player, flags in zip(world.players, words):
            world.word(player, A1Q2, flags)
        put_rec(rec2, state, log, is_open)
        e.w32(event + 0x14, came)
        e.w32(event + 0x18, into)
        e.call(0x590FA0, ecx=rec2, edx=event, require_return=True)
        return [byte(rec2 + 0xC), byte(rec2 + 0xB), *(world.word(p, A1Q2) for p in world.players)]
    if kind == "den_killed":
        is_open, state, log, total, dead, populated, total_rooms, killer_idx = f[:8]
        put_rec(rec1, state, log, is_open)
        if state >= 4:
            e.w32(rec1 + 0xC0, 0)
        e.w32(world.den_level_rec + 4, populated)
        e.w32(world.den_level_rec + 0x2CC, total)
        e.w32(world.den_level_rec + 0x2D0, dead)
        world.total_rooms = total_rooms
        for index in range(3):
            flags, level, party = f[8 + 3 * index : 11 + 3 * index]
            player = world.players[index]
            world.word(player, A1Q1, flags)
            player.level = level
            player.room = world.den_room if level == DEN_LEVEL else world.town_a2_room if level == 40 else world.town_a1_room
            player.party = party
        world.set_parties()
        killer = world.players[killer_idx].unit if killer_idx >= 0 else 0
        death = world.operate(lead, 0, {8: world.monster, 0xC: killer})
        cb = e.r32(rec1 + 0xC0)
        if cb:
            e.call(cb, ecx=rec1, edx=death, require_return=True)
        remaining = e.call(0x5901E0, ecx=rec1, require_return=True)
        news_before_timer = int(world.count("news") > 0)
        timer_fired = int(world.timer_cb != 0)
        if world.timer_cb:
            e.call(world.timer_cb, ecx=world.game, edx=rec1, require_return=True)
        voice_mask = 0
        for entry in world.log:
            if entry[0] == "sound" and entry[2] == 0x23:
                for index, player in enumerate(world.players):
                    if entry[1] == player.unit:
                        voice_mask |= 1 << index
        game_bit13 = (world.flags_word(world.game_bytes, A1Q1) >> 13) & 1
        return [
            byte(rec1 + 0xC), log if timer_fired else byte(rec1 + 0xB), int(e.r32(rec1 + 0xA8) != 0),
            remaining, timer_fired, byte(rec1 + 0xB), game_bit13,
            *(world.word(p, A1Q1) for p in world.players), voice_mask, news_before_timer,
        ]
    if kind == "burial_killed":
        is_open, log = f[0], f[1]
        put_rec(rec2, 3, log, is_open)
        for index in range(3):
            flags, pos, party = f[2 + 3 * index : 5 + 3 * index]
            player = world.players[index]
            world.word(player, A1Q2, flags)
            player.party = party
            if pos == 0:
                player.level = 40
                player.room = world.town_a2_room
            elif pos == 1:
                player.level = TOWN_LEVEL
                player.room = world.town_a1_room
            elif pos == 2:
                player.level = BURIAL_LEVEL
                player.room = world.boss_room
            elif pos == 3:
                player.level = BURIAL_LEVEL
                player.room = world.adj_room
            else:
                player.level = BURIAL_LEVEL
                player.room = world.far_room
        world.set_parties()
        death = world.operate(lead, 0, {8: world.monster, 0xC: lead.unit})
        e.call(0x590EC0, ecx=rec2, edx=death, require_return=True)
        if world.timer_cb:
            e.call(world.timer_cb, ecx=world.game, edx=rec2, require_return=True)
        voice_mask = 0
        for entry in world.log:
            if entry[0] == "sound" and entry[2] == 0x22:
                for index, player in enumerate(world.players):
                    if entry[1] == player.unit:
                        voice_mask |= 1 << index
        game_bit13 = (world.flags_word(world.game_bytes, A1Q2) >> 13) & 1
        return [
            byte(rec2 + 0xC), byte(rec2 + 0xB), int(e.r32(rec2 + 0xA8) != 0),
            int(world.timer_cb != 0), game_bit13,
            *(world.word(p, A1Q2) for p in world.players), voice_mask,
        ]
    if kind == "den_left":
        if f[0]:
            world.enlist(data1, lead)
        if f[1]:
            world.enlist(rec1 + 0x1C, lead)
        e.call(e.r32(rec1 + 0xC8), ecx=rec1, edx=event, require_return=True)
        return [int(world.listed(data1, lead)), int(world.listed(rec1 + 0x1C, lead))]
    if kind == "burial_left":
        if f[0]:
            world.enlist(rec2 + 0x1C, lead)
        e.call(e.r32(rec2 + 0xC8), ecx=rec2, edx=event, require_return=True)
        return [int(world.listed(rec2 + 0x1C, lead))]
    if kind == "den_log_filter":
        world.word(lead, A1Q1, f[0])
        e.call(0x58FBE0, lead.unit, ecx=world.game, edx=lead.unit, require_return=True)
        return [int(world.count("news") > 0)]
    world.word(lead, A1Q2, f[0])
    e.call(0x590830, lead.unit, ecx=world.game, edx=lead.unit, require_return=True)
    return [int(world.count("news") > 0)]


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    world = DenBurial(exe)
    if mutant:
        rig.patch(world.e, mutant)
    for case in cases:
        yield " ".join(map(str, answer(world, case)))


if __name__ == "__main__":
    rig.run_cli(__doc__, "quest_den_burial_steps.py", gen, answers, MUTANTS)
