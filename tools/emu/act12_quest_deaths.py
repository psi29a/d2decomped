# SPDX-License-Identifier: GPL-3.0-or-later
"""Who acts 1's and 2's boss deaths credit, by game.exe's own death callbacks.

    export D2_MPQ_DIR=/path/to/d2
    uv run python act12_quest_deaths.py gen 6000 1 > cases.txt
    uv run python act12_quest_deaths.py game cases.txt > g.txt
    ../../build/tests/test_act12_quest_deaths --cases cases.txt | diff g.txt -
    uv run python act12_quest_deaths.py inc 600 1 > ../../tests/act12_quest_deaths_cases.inc
    uv run python act12_quest_deaths.py --mutation-check

The record's +0xc0 runs for real on a record built by its init, for Blood
Raven (a1q2, FUN_00590ec0), the Countess (a1q5, FUN_00595710), Andariel
(a1q6, FUN_005965a0), Radament (a2q1, FUN_00599020), the Summoner (a2q5,
FUN_0059c150) and Duriel (a2q6, FUN_0059d050); then every callback it gives
the player loop (FUN_005537d0), in order, for each of three players, and for
each party call (FUN_00540510) that call's callback for each member. Hooked:
the players' data and party, the units' rooms and the rooms near one
(FUN_00619790), a room's level and act, the timers, the unit events
(FUN_00553380, recorded), the drops (FUN_00559a30, counted), the next
difficulty (FUN_00538680, recorded), whether the player carries a Book of
Skill (FUN_00558110) and the client messages.

A case line is `seq QUEST OPEN KILLER P0 P1 P2`. OPEN is the record's +9,
KILLER a player index or -1, and a player is `near:act:party:bits:book`: near
0 (another level), 1 (the dead one's room), 2 (a room next to it) or 3 (a far
room of its level), act 1 or 2 (a player near 1..3 is in the boss's), party
-1 to 1, book 1 when they carry a Book of Skill. The answer is
`seq STATE BITS0 BITS1 BITS2 NEXT EVENTS DROPS`: the record's state (+0xc),
each player's quest word, who got the next difficulty (`0,2` or `-`), the
unit events sent (`player.event`, or `-`) and the items dropped.
"""
# gaps-runs: 0x590c40 0x590d60 0x590dd0 0x590e30 0x590e70 0x590ec0 0x591210 0x594dd0 0x594f10 0x595320
# gaps-runs: 0x595370 0x5953d0 0x595710 0x595920 0x596170 0x596210 0x596260 0x596320 0x5963e0 0x596440
# gaps-runs: 0x5965a0 0x596990 0x598d40 0x598dc0 0x598e20 0x598fa0 0x599020 0x599340 0x59be70 0x59c020
# gaps-runs: 0x59c0a0 0x59c0f0 0x59c150 0x59c280 0x59cf20 0x59cfb0 0x59d050 0x59d5b0
import random

import emu
from _act4_world import ALLOC, BIT_SET, FLAG_BYTES, PLAYER_DATA, fmt_bits, parse_bits, run_cli

# quest: record id, quest word, init, death callback, act, boss level, boss class
QUESTS = {
    "a1q2": (2, 2, 0x591210, 0x590EC0, 1, 17, 0x17),
    "a1q5": (5, 5, 0x595920, 0x595710, 1, 25, 0x2D),
    "a1q6": (6, 6, 0x596990, 0x5965A0, 1, 37, 0x9C),
    "a2q1": (8, 9, 0x599340, 0x599020, 2, 49, 0xE5),
    "a2q5": (12, 13, 0x59C280, 0x59C150, 2, 74, 0xFA),
    "a2q6": (13, 14, 0x59D5B0, 0x59D050, 2, 73, 0xD3),
}
TOWN = {1: 1, 2: 40}
BOSS_ROOM, NEXT_ROOM, FAR_ROOM = 0x100, 0x101, 0x102
MONSTER_ID = 0x55
MUTANTS = ("no_near_next_door", "shut_ignored", "no_party", "events_dropped", "killer_ignored")


def gen(count, seed, quests=tuple(QUESTS)):
    """Case lines: a death with three players around, the first in the boss's level."""
    rng = random.Random(seed)
    for seq in range(count):
        quest = rng.choice(quests)
        _, word, *_, act, _, _ = QUESTS[quest]
        players = []
        for index in range(3):
            near = rng.choice((1, 2, 3) if index == 0 else (0, 1, 1, 2, 3))
            theirs = act if near else rng.choice((1, 2))
            party = rng.choice((-1, 0, 0, 1))
            bits = fmt_bits([(word, bit) for bit in (0, 1, 3, 4, 5, 13, 15) if rng.random() < 0.12])
            players.append(f"{near}:{theirs}:{party}:{bits}:{int(rng.random() < 0.3)}")
        killer = rng.choice([-1] + [i for i, p in enumerate(players) if p[0] in "12"])
        yield f"{seq} {quest} {rng.choice((0, 1, 1, 1))} {killer} " + " ".join(players)


class Game:
    """game.exe with three players, a monster and the game around a record."""

    def __init__(self, exe=None):
        """Allocate and hook."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.record, self.event = e.alloc(0x2000), e.alloc(0x200), e.alloc(0x40)
        self.monster, self.qlist, self.rooms = e.alloc(0x100), e.alloc(0x40), e.alloc(16)
        self.rng, self.spare = e.alloc(16), e.alloc(0x200)
        self.players, self.flags, self.bytes, self.pdata = [], [], [], {}
        for _ in range(3):
            unit, pdata, flags, raw = e.alloc(0x100), e.alloc(0x100), e.alloc(16), e.alloc(FLAG_BYTES)
            e.w32(flags, raw)
            for difficulty in range(3):
                e.w32(pdata + 0x10 + 4 * difficulty, flags)
            self.players.append(unit)
            self.flags.append(flags)
            self.bytes.append(raw)
            self.pdata[unit] = pdata
        self.info, self.room_of, self.level_of = [], {}, {}
        self.loops, self.party_loops, self.opened, self.events, self.drops = [], [], [], [], 0
        self.near_door, self.parties, self.voices = True, True, True

        def who(unit):
            """The player index of a unit."""
            return self.players.index(unit)

        def rooms_near(e):
            """FUN_00619790 (room, &list, &count)."""
            room = e.arg(0)
            near = (room,)
            if room in (BOSS_ROOM, NEXT_ROOM) and self.near_door:
                near = (BOSS_ROOM, NEXT_ROOM)
            for index, one in enumerate(near):
                e.w32(self.rooms + 4 * index, one)
            e.w32(e.arg(1), self.rooms)
            e.w32(e.arg(2), len(near))
            return 0

        def loop(e):
            """FUN_005537d0 (game, context, callback)."""
            self.loops.append((e.arg(0), e.arg(1)))
            return 0

        def party(e):
            """FUN_00554630 (unit): its party's id, 0xffff with none."""
            return self.info[who(e.mu.reg_read(emu.UC_X86_REG_ECX))][2] & 0xFFFF

        def party_loop(e):
            """FUN_00540510 (game, party, callback, context)."""
            self.party_loops.append((e.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFF, e.arg(0)))
            return 0

        def event(e):
            """FUN_00553380 (unit, event)."""
            if self.voices:
                self.events.append((who(e.mu.reg_read(emu.UC_X86_REG_ECX)), e.mu.reg_read(emu.UC_X86_REG_EDX)))
            return 0

        def next_difficulty(e):
            """FUN_00538680: the player's client (FUN_005531c0 hands the unit on)."""
            self.opened.append(who(e.mu.reg_read(emu.UC_X86_REG_ECX)))
            return 0

        def drop(_):
            """FUN_00559a30."""
            self.drops += 1
            return 0

        e.hook(PLAYER_DATA, lambda e: self.pdata[e.arg(0)], 1)
        e.hook(ALLOC, lambda e: e.alloc(e.mu.reg_read(emu.UC_X86_REG_EDX)), 3)
        e.hook(0x620BB0, lambda e: self.room_of[e.arg(0)], 1)
        e.hook(0x619790, rooms_near, 3)
        e.hook(0x61A1B0, lambda e: self.level_of[e.arg(0)], 1)
        e.hook(0x6427F0, lambda e: int(e.arg(0) >= 40), 1)
        e.hook(0x552F60, lambda e: self.monster, 1)
        e.hook(0x558110, lambda e: self.info[who(e.mu.reg_read(emu.UC_X86_REG_EDX))][3], 1)
        e.hook(0x5537D0, loop, 2)
        e.hook(0x554630, party, 0)
        e.hook(0x540510, party_loop, 2)
        e.hook(0x553380, event, 1)
        e.hook(0x5531C0, lambda e: e.mu.reg_read(emu.UC_X86_REG_ECX), 1)
        e.hook(0x538680, next_difficulty, 1)
        e.hook(0x559A30, drop, 5)
        e.hook(0x5438B0, lambda e: self.rng, 0)
        e.hook(0x543F10, lambda e: 0, 1)
        e.hook(0x544070, lambda e: 0, 2)
        e.hook(0x544720, lambda e: 0, 1)
        e.hook(0x545760, lambda e: 0, 0)
        e.hook(0x545920, lambda e: 0, 1)
        e.hook(0x545990, lambda e: 0, 1)
        e.hook(0x53D710, lambda e: 0, 0)
        e.hook(0x620870, lambda e: 0, 2)
        e.hook(0x595420, lambda e: 0, 2)
        e.hook(0x5954F0, lambda e: 0, 2)
        e.hook(0x5417D0, lambda e: 0, 4)

    def die(self, quest, is_open, killer, players):
        """The record's death callback, then its loops for each player."""
        e = self.e
        record_id, word, init, death, act, level, boss = QUESTS[quest]
        e.mu.mem_write(self.record, bytes(0x200))
        e.w32(self.record + 4, self.game)
        e.call(init, ecx=self.record)
        data = e.r32(self.record + 0x18)
        if not data:
            e.w32(self.record + 0x18, self.spare)
            data = self.spare
        e.mu.mem_write(self.record + 9, bytes([is_open]))
        e.w32(self.record, record_id)
        e.w32(self.record + 0xF4, 0)
        e.w32(self.qlist, self.record)
        e.w32(self.game + 0x10F4, self.qlist)
        self.info, self.loops, self.opened, self.events, self.drops = [], [], [], [], 0
        self.room_of = {self.monster: BOSS_ROOM}
        self.level_of = {BOSS_ROOM: level, NEXT_ROOM: level, FAR_ROOM: level}
        for index, text in enumerate(players):
            near, theirs, party, bits, book = text.split(":")
            self.info.append((int(near), int(theirs), int(party), int(book)))
            room = {0: 0x200 + index, 1: BOSS_ROOM, 2: NEXT_ROOM, 3: FAR_ROOM}[int(near)]
            if int(near) == 0:
                self.level_of[room] = TOWN[int(theirs)]
            self.room_of[self.players[index]] = room
            e.mu.mem_write(self.bytes[index], bytes(FLAG_BYTES))
            for one_word, bit in parse_bits(bits):
                e.call(BIT_SET, self.flags[index], one_word, bit)
        e.w32(self.monster + 4, boss)
        e.w32(self.monster + 0xC, MONSTER_ID)
        unit = self.players[killer] if killer >= 0 else 0
        e.mu.mem_write(self.event, b"".join(v.to_bytes(4, "little") for v in (self.game, 0, self.monster, unit)))
        def party_calls():
            """Each party call's callback for each member, in the order made."""
            made, self.party_loops = self.party_loops, []
            for party_id, member_callback in made:
                for member in range(3):
                    if self.parties and self.info[member][2] == party_id:
                        e.call(member_callback, 0, ecx=self.game, edx=self.players[member])

        self.party_loops = []
        e.call(death, ecx=self.record, edx=self.event)
        party_calls()                                   # FUN_0059d050 calls the killer's party itself
        for context, callback in list(self.loops):
            for index in range(3):
                e.call(callback, context, ecx=self.game, edx=self.players[index])
                party_calls()
        if quest == "a2q1":                             # the books (data+0xc) drop after the loops, which run later here
            self.drops += e.r32(data + 0xC)
        bits = []
        for index in range(3):
            raw = e.read(self.bytes[index], FLAG_BYTES)
            bits.append([(word, b) for b in range(16) if raw[(word * 16 + b) // 8] >> (word * 16 + b) % 8 & 1])
        return e.read(self.record + 0xC, 1)[0], bits, sorted(set(self.opened)), sorted(self.events), self.drops


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line."""
    game = Game(exe)
    game.near_door = mutant != "no_near_next_door"
    game.parties = mutant != "no_party"
    game.voices = mutant != "events_dropped"
    for text in lines:
        seq, quest, is_open, killer, *players = text.split()
        is_open = 1 if mutant == "shut_ignored" else int(is_open)
        killer = -1 if mutant == "killer_ignored" else int(killer)
        state, bits, opened, events, drops = game.die(quest, is_open, killer, players)
        yield (f"{seq} {state} " + " ".join(map(fmt_bits, bits)) + " " + (",".join(map(str, opened)) or "-") + " "
               + (",".join(f"{who}.{what}" for who, what in events) or "-") + f" {drops}")


def mutation_check(exe=None):
    """A baseline that credits, opens, speaks and drops, then each mutant must change it."""
    cases = list(gen(3000, 5))
    base = list(answers(cases, exe))
    opened = sum(got.split()[-3] != "-" for got in base)
    spoke = sum(got.split()[-2] != "-" for got in base)
    dropped = sum(got.split()[-1] != "0" for got in base)
    if min(opened, spoke, dropped) < 100:
        raise SystemExit(f"act12_quest_deaths: {opened} difficulties, {spoke} voiced, {dropped} drops")
    print(f"ok: {len(cases)} deaths, {opened} opening a difficulty, {spoke} with events, {dropped} with drops")
    for mutant in MUTANTS:
        wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base))
        if not wrong:
            raise SystemExit(f"act12_quest_deaths: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


if __name__ == "__main__":
    run_cli(__doc__, "act12_quest_deaths.py", gen, answers, mutation_check, "Who acts 1's and 2's boss deaths credit")
