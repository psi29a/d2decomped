# SPDX-License-Identifier: GPL-3.0-or-later
"""Who act 5's boss deaths credit, by game.exe's own death callbacks.

    export D2_MPQ_DIR=/path/to/d2
    uv run python act5_quest_deaths.py gen 6000 1 > cases.txt
    uv run python act5_quest_deaths.py game cases.txt > g.txt
    uv run python act5_quest_deaths.py inc 600 1 > ../../tests/act5_quest_deaths_cases.inc
    uv run python act5_quest_deaths.py --mutation-check

FUN_00587330 (Shenk), FUN_0058b7a0 (Nihlathak), FUN_0058c9a0 (the last of the
Ancients, awake, no portal open) and FUN_0058df20 (Baal) run for real on
records built by their inits, then the callbacks they give the player loop, for
each of three players, and the party calls' callbacks for each member. The
world and its hooks are act12_quest_deaths.py's; the experience (FUN_0058c5c0),
the Ancients' death missile and Baal's gold, save and light are hooked.

A case line is `seq QUEST OPEN KILLER P0 P1 P2`, a player
`near:act:party:bits:low`: as act12_quest_deaths.py's, the act 1 or 5, and LOW
1 for a level below 20. near 0 is a town, 1..3 are the boss's level. Bits are
of the quest's word, and for Nihlathak word 0x25 bits 0 and 1 (the Prison of
Ice). The answer is `seq BITS0 BITS1 BITS2 NEXT EVENTS EXP GOLD`.
"""
import random

import emu
from _act4_world import BIT_SET, FLAG_BYTES, fmt_bits, parse_bits, run_cli
from act12_quest_deaths import BOSS_ROOM, FAR_ROOM, MONSTER_ID, NEXT_ROOM, Game

# quest: record id, quest word, init, death callback, boss level, boss class
QUESTS = {
    "a5q1": (0x1F, 0x23, 0x5876E0, 0x587330, 110, 0x1F),
    "a5q4": (0x22, 0x26, 0x58BB20, 0x58B7A0, 124, 0x20E),
    "a5q5": (0x23, 0x27, 0x58CE30, 0x58C9A0, 120, 0x21C),
    "a5q6": (0x24, 0x28, 0x58E500, 0x58DF20, 132, 0x220),
}
TOWN = {1: 1, 5: 109}
MUTANTS = ("no_near_next_door", "shut_ignored", "no_party", "events_dropped", "killer_ignored", "level_ignored")


def gen(count, seed):
    """Case lines: a death with three players around, the first in the boss's level."""
    rng = random.Random(seed)
    for seq in range(count):
        quest = rng.choice(tuple(QUESTS))
        word = QUESTS[quest][1]
        players = []
        for index in range(3):
            near = rng.choice((1, 2, 3) if index == 0 else (0, 1, 1, 2, 3))
            theirs = 5 if near else rng.choice((1, 5))
            party = rng.choice((-1, 0, 0, 1))
            bits = [(word, bit) for bit in (0, 1, 13, 14) if rng.random() < 0.12]
            if quest == "a5q4":
                bits = [(0x25, bit) for bit in (0, 1) if rng.random() < 0.35] + bits
            players.append(f"{near}:{theirs}:{party}:{fmt_bits(bits)}:{int(rng.random() < 0.2)}")
        yield f"{seq} {quest} {rng.choice((0, 1, 1, 1))} {rng.choice((-1, 0, 1, 2))} " + " ".join(players)


class Act5(Game):
    """game.exe with three players around one of act 5's bosses."""

    def __init__(self, exe=None):
        """Hook act 5's extras over the shared world."""
        super().__init__(exe)
        e = self.e
        self.paid, self.gold, self.level_gate = [], 0, True

        def experience(e):
            """FUN_0058c5c0: the player in ESI."""
            self.paid.append(self.players.index(e.mu.reg_read(emu.UC_X86_REG_ESI)))
            return 0

        def pile(_):
            """FUN_0055b030: a gold pile."""
            self.gold += 1
            return 0

        def level(e):
            """FUN_006253b0 (unit, stat 12, 0)."""
            low = self.info[self.players.index(e.arg(0))][3]
            return 19 if low and self.level_gate else 20

        e.hook(0x6427F0, lambda e: 4 if e.arg(0) >= 109 else 0, 1)
        e.hook(0x6253B0, level, 3)
        e.hook(0x58C5C0, experience, 1)
        e.hook(0x55B030, pile, 1)
        e.hook(0x544300, lambda e: 0, 3)
        e.hook(0x52E2A0, lambda e: 0, 0)
        e.hook(0x56EDE0, lambda e: 0, 5)
        e.hook(0x58C8D0, lambda e: 0, 1)
        e.hook(0x555230, lambda e: 0, 7)

    def die_act5(self, quest, is_open, killer, players):
        """The record's death callback, then its loops for each player."""
        e = self.e
        record_id, word, init, death, level, boss = QUESTS[quest]
        e.mu.mem_write(self.record, bytes(0x200))
        e.w32(self.record + 4, self.game)
        e.call(init, ecx=self.record)
        data = e.r32(self.record + 0x18)
        if not data:
            e.w32(self.record + 0x18, self.spare)
            data = self.spare
        e.mu.mem_write(data, bytes(0x100))
        if quest == "a5q5":   # heard, awake, no portal open, one Ancient left
            e.mu.mem_write(data + 0x10, b"\x01\x01")
            e.w32(data + 0x44, 1)
        e.mu.mem_write(self.record + 9, bytes([is_open]))
        e.w32(self.record, record_id)
        e.w32(self.record + 0xF4, 0)
        e.w32(self.qlist, self.record)
        e.w32(self.game + 0x10F4, self.qlist)
        self.info, self.loops, self.opened, self.events, self.paid, self.gold = [], [], [], [], [], 0
        self.room_of = {self.monster: BOSS_ROOM}
        self.level_of = {BOSS_ROOM: level, NEXT_ROOM: level, FAR_ROOM: level}
        for index, text in enumerate(players):
            near, theirs, party, bits, low = text.split(":")
            self.info.append((int(near), int(theirs), int(party), int(low)))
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
        e.call(death, ecx=self.record, edx=self.event)
        # Calls made in the death body (none expected) before those of its loops.
        for context, callback in list(self.loops):
            for index in range(3):
                e.call(callback, context, ecx=self.game, edx=self.players[index])
                made, self.party_loops = self.party_loops, []
                for party_id, member_callback in made:
                    for member in range(3):
                        if self.parties and self.info[member][2] == party_id:
                            e.call(member_callback, 0, ecx=self.game, edx=self.players[member])
        bits = []
        for index in range(3):
            raw = e.read(self.bytes[index], FLAG_BYTES)
            words = (0x25, word) if quest == "a5q4" else (word,)
            bits.append([(w, b) for w in words for b in range(16) if raw[(w * 16 + b) // 8] >> (w * 16 + b) % 8 & 1])
        # Baal's gold drops after the loops in game.exe (data +0x88 piles); the loops run later here.
        gold = e.r32(data + 0x88) if quest == "a5q6" and killer >= 0 and self.first_kill(players[killer], word) else 0
        return bits, sorted(set(self.opened)), sorted(self.events), sorted(self.paid), gold

    def first_kill(self, spec, word):
        """Whether the killer lacked bit 0 when Baal fell."""
        return (word, 0) not in parse_bits(spec.split(":")[3])


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line."""
    game = Act5(exe)
    game.near_door = mutant != "no_near_next_door"
    game.parties = mutant != "no_party"
    game.voices = mutant != "events_dropped"
    game.level_gate = mutant != "level_ignored"
    for text in lines:
        seq, quest, is_open, killer, *players = text.split()
        is_open = 1 if mutant == "shut_ignored" else int(is_open)
        killer = -1 if mutant == "killer_ignored" else int(killer)
        bits, opened, events, paid, gold = game.die_act5(quest, is_open, killer, players)
        yield (f"{seq} " + " ".join(map(fmt_bits, bits)) + " " + (",".join(map(str, opened)) or "-") + " "
               + (",".join(f"{who}.{what}" for who, what in events) or "-") + " " + (",".join(map(str, paid)) or "-") + f" {gold}")


def mutation_check(exe=None):
    """A baseline that credits, opens, speaks, pays and drops, then each mutant must change it."""
    cases = list(gen(3000, 5))
    base = list(answers(cases, exe))
    opened, spoke, paid, dropped = (sum(got.split()[at] not in ("-", "0") for got in base) for at in (-4, -3, -2, -1))
    if min(opened, spoke, paid, dropped) < 50:
        raise SystemExit(f"act5_quest_deaths: {opened} difficulties, {spoke} voiced, {paid} paid, {dropped} gold")
    print(f"ok: {len(cases)} deaths, {opened} opening a difficulty, {spoke} with events, {paid} paying, {dropped} with gold")
    for mutant in MUTANTS:
        wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base))
        if not wrong:
            raise SystemExit(f"act5_quest_deaths: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


if __name__ == "__main__":
    run_cli(__doc__, "act5_quest_deaths.py", gen, answers, mutation_check, "Who act 5's boss deaths credit")
