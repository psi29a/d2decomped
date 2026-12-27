# SPDX-License-Identifier: GPL-3.0-or-later
"""Who Izual's and Diablo's deaths credit, by game.exe's own death callbacks.

    export D2_MPQ_DIR=/path/to/d2
    uv run python act4_quest_deaths.py gen 3000 1 > cases.txt
    uv run python act4_quest_deaths.py game cases.txt > g.txt
    ../../build/tests/test_act4_quest_deaths --cases cases.txt | diff g.txt -
    uv run python act4_quest_deaths.py inc 400 1 > ../../tests/act4_quest_deaths_cases.inc
    uv run python act4_quest_deaths.py --mutation-check

FUN_005b4020 (Izual) and FUN_005b52e0 (Diablo) run for real on records built
by their inits, then every callback they give the player loop (FUN_005537d0),
in order, for each of three players: FUN_005b3f20, LAB_005b3de0 (with LAB_005b3d70
over the party), LAB_005b3cd0;
FUN_005b5140 (with FUN_005b4d20), LAB_005b4df0 (with FUN_005b4da0 over the
party), LAB_005b4970 and FUN_005b49c0. Hooked: the players' data and party,
the units' rooms and the rooms near one (FUN_00619790), a room's level and
act, the timers, the sounds, the next difficulty (FUN_00538680, recorded) and
the client messages.

A case line is `seq QUEST OPEN EXPANSION KILLER STATE P0 P1 P2`. OPEN is the
record's +9 (0 when the game's first player had the quest done), KILLER a
player index or -1, and a player is `near:act:party:bits`: near 0 (elsewhere),
1 (the dead one's room) or 2 (a room next to it), act 1 or 4, party -1 to 1.
The answer is `seq STATE DUE BITS0 BITS1 BITS2 NEXT`: the record's state, the
ghost due (data +0x10) or Diablo dead (+0x14), each player's act 4 bits and
who got the next difficulty (`0,2` or `-`).
"""
import random

import emu
from _act4_world import ALLOC, BIT_SET, FLAG_BYTES, INITS, PLAYER_DATA, WORDS, fmt_bits, parse_bits, run_cli

DEATH = {"a4q1": 0x5B4020, "a4q2": 0x5B52E0}
QUEST_ID = {"a4q1": 0x16, "a4q2": 0x17}
BOSS = {"a4q1": 0x100, "a4q2": 0xF3}
BOSS_ROOM, NEXT_ROOM, FAR_ROOM = 0x100, 0x101, 0x200
ROOMS_NEAR = {BOSS_ROOM: (BOSS_ROOM, NEXT_ROOM), NEXT_ROOM: (NEXT_ROOM, BOSS_ROOM), FAR_ROOM: (FAR_ROOM,)}
BITS = {"a4q1": [(0x19, b) for b in (0, 1, 2, 4, 5, 13)], "a4q2": [(0x1A, b) for b in (0, 1, 3, 9, 13)]}
MUTANTS = ("no_near_next_door", "shut_ignored", "bit14_dropped", "killer_ignored")


def gen(count, seed):
    """Case lines: a death with three players around."""
    rng = random.Random(seed)
    for seq in range(count):
        quest = rng.choice(("a4q1", "a4q2"))
        players = []
        for index in range(3):
            near = 1 if index == 0 else rng.choice((0, 1, 2))
            act = 4 if near else rng.choice((1, 4))
            party = rng.choice((-1, 0, 0, 1))
            bits = fmt_bits([one for one in BITS[quest] if rng.random() < 0.15])
            players.append(f"{near}:{act}:{party}:{bits}")
        near_ones = [-1] + [i for i, p in enumerate(players) if p[0] != "0"]
        yield (f"{seq} {quest} {rng.choice((0, 1, 1))} {rng.randrange(2)} {rng.choice(near_ones)} "
               f"{rng.randrange(1, 4)} " + " ".join(players))


class Game:
    """game.exe with three players, a monster and the game around a record."""

    def __init__(self, exe=None):
        """Allocate and hook."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.record, self.event = e.alloc(0x2000), e.alloc(0x100), e.alloc(0x40)
        self.monster, self.data, self.qlist, self.rooms = e.alloc(0x100), e.alloc(0x100), e.alloc(0x40), e.alloc(16)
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
        self.info, self.room_of, self.loops, self.party_loops, self.opened = [], {}, [], [], []
        self.near_door = True

        def rooms_near(e):
            """FUN_00619790 (room, &list, &count)."""
            near = ROOMS_NEAR[e.arg(0)] if self.near_door else (e.arg(0),)
            for index, room in enumerate(near):
                e.w32(self.rooms + 4 * index, room)
            e.w32(e.arg(1), self.rooms)
            e.w32(e.arg(2), len(near))
            return 0

        def loop(e):
            """FUN_005537d0 (game, context, callback)."""
            self.loops.append((e.arg(0), e.arg(1)))
            return 0

        def party(e):
            """FUN_00554630 (unit): its party's id, 0xffff with none."""
            return self.info[self.players.index(e.mu.reg_read(emu.UC_X86_REG_ECX))][2] & 0xFFFF

        def party_loop(e):
            """FUN_00540510 (game, party, callback, context)."""
            self.party_loops.append((e.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFF, e.arg(0)))
            return 0

        def next_difficulty(e):
            """FUN_00538680: the player's client (FUN_005531c0 hands the unit on)."""
            self.opened.append(self.players.index(e.mu.reg_read(emu.UC_X86_REG_ECX)))
            return 0

        e.hook(PLAYER_DATA, lambda e: self.pdata[e.arg(0)], 1)
        e.hook(ALLOC, lambda e: e.alloc(e.mu.reg_read(emu.UC_X86_REG_EDX)), 3)
        e.hook(0x620BB0, lambda e: self.room_of[e.arg(0)], 1)
        e.hook(0x619790, rooms_near, 3)
        e.hook(0x61A1B0, lambda e: e.arg(0), 1)
        e.hook(0x6427F0, lambda e: self.acts[e.arg(0)], 1)
        e.hook(0x5537D0, loop, 2)
        e.hook(0x554630, party, 0)
        e.hook(0x540510, party_loop, 2)
        e.hook(0x5531C0, lambda e: e.mu.reg_read(emu.UC_X86_REG_ECX), 1)
        e.hook(0x53D710, lambda e: 0, 0)
        e.hook(0x553380, lambda e: 0, 1)
        e.hook(0x538680, next_difficulty, 1)
        e.hook(0x620870, lambda e: 0, 2)
        e.hook(0x543F10, lambda e: 0, 1)
        e.hook(0x544070, lambda e: 0, 2)
        e.hook(0x545760, lambda e: 0, 0)
        e.hook(0x545920, lambda e: 0, 1)
        e.hook(0x545990, lambda e: 0, 1)

    def die(self, quest, is_open, expansion, killer, state, players):
        """The record's death callback, then its loops for each player."""
        e = self.e
        e.mu.mem_write(self.record, bytes(0x100))
        e.w32(self.record + 4, self.game)
        e.call(INITS[quest], ecx=self.record)
        e.mu.mem_write(self.data, bytes(0x100))
        e.w32(self.record + 0x18, self.data)
        e.w32(self.record, QUEST_ID[quest])
        e.mu.mem_write(self.record + 9, bytes([is_open]))
        e.mu.mem_write(self.record + 0xC, bytes([state]))
        e.w32(self.qlist, self.record)
        e.w32(self.game + 0x10F4, self.qlist)
        e.w32(self.game + 0x70, expansion)
        self.info, self.acts, self.loops, self.opened = [], {}, [], []
        self.room_of = {self.monster: BOSS_ROOM}
        for index, text in enumerate(players):
            near, act, party, bits = text.split(":")
            self.info.append((int(near), int(act), int(party)))
            room = {0: FAR_ROOM, 1: BOSS_ROOM, 2: NEXT_ROOM}[int(near)]
            # A room stands for its level here: a player elsewhere in act 1 has its own.
            if int(act) == 1:
                room = FAR_ROOM + 1 + index
                ROOMS_NEAR[room] = (room,)
            self.room_of[self.players[index]] = room
            self.acts[room] = 0 if int(act) == 1 else 3
            e.mu.mem_write(self.bytes[index], bytes(FLAG_BYTES))
            for word, bit in parse_bits(bits):
                e.call(BIT_SET, self.flags[index], word, bit)
        e.w32(self.monster + 4, BOSS[quest])
        unit = self.players[killer] if killer >= 0 else 0
        e.mu.mem_write(self.event, b"".join(v.to_bytes(4, "little") for v in (self.game, 0, self.monster, unit)))
        e.call(DEATH[quest], ecx=self.record, edx=self.event)
        for context, callback in list(self.loops):
            if callback in (0x5B3940, 0x5B4E40):        # the quest log to each player
                continue
            for index in range(3):
                self.party_loops = []
                e.call(callback, context, ecx=self.game, edx=self.players[index])
                for party_id, member_callback in self.party_loops:
                    for member in range(3):
                        if self.info[member][2] == party_id and member_callback in (0x5B4DA0, 0x5B3D70):
                            e.call(member_callback, 0, ecx=self.game, edx=self.players[member])
        due = e.read(self.data + (0x10 if quest == "a4q1" else 0x14), 1)[0]
        bits = []
        for index in range(3):
            raw = e.read(self.bytes[index], FLAG_BYTES)
            bits.append([(w, b) for w in WORDS for b in range(16) if raw[(w * 16 + b) // 8] >> (w * 16 + b) % 8 & 1])
        return e.read(self.record + 0xC, 1)[0], due, bits, sorted(set(self.opened))


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line."""
    game = Game(exe)
    game.near_door = mutant != "no_near_next_door"
    for text in lines:
        seq, quest, is_open, expansion, killer, state, *players = text.split()
        is_open = 1 if mutant == "shut_ignored" else int(is_open)
        killer = -1 if mutant == "killer_ignored" else int(killer)
        record_state, due, bits, opened = game.die(quest, is_open, int(expansion), killer, int(state), players)
        if mutant == "bit14_dropped":
            bits = [[one for one in mine if one[1] != 14] for mine in bits]
        yield (f"{seq} {record_state} {due} " + " ".join(map(fmt_bits, bits)) + " "
               + (",".join(map(str, opened)) or "-"))


def mutation_check(exe=None):
    """A baseline that credits, shuts and opens, then each mutant must change it."""
    cases = list(gen(3000, 5))
    base = list(answers(cases, exe))
    opened = sum(not got.endswith(" -") for got in base)
    if opened < 100:
        raise SystemExit(f"act4_quest_deaths: only {opened} next difficulties")
    print(f"ok: {len(cases)} deaths, {opened} opening a difficulty")
    for mutant in MUTANTS:
        wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base))
        if not wrong:
            raise SystemExit(f"act4_quest_deaths: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


if __name__ == "__main__":
    run_cli(__doc__, "act4_quest_deaths.py", gen, answers, mutation_check, "Who Izual's and Diablo's deaths credit")
