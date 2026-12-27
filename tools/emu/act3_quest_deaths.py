# SPDX-License-Identifier: GPL-3.0-or-later
"""Who the Council's and Mephisto's deaths credit, by game.exe's own death callbacks.

    export D2_MPQ_DIR=/path/to/d2
    uv run python act3_quest_deaths.py gen 6000 1 > cases.txt
    uv run python act3_quest_deaths.py game cases.txt > g.txt
    ../../build/tests/test_act3_quest_deaths --cases cases.txt | diff g.txt -
    uv run python act3_quest_deaths.py inc 600 1 > all.inc    # the test keeps its a3q5 cases
    uv run python act3_quest_deaths.py --mutation-check

FUN_005bbc00 (the Council, both drop rounds done: data +0xd, +0xe) and
FUN_005bc8b0 (Mephisto) run for real on records built by their inits, then the
callbacks they give the player loop, for each of three players, and the party
calls' callbacks for each member. The world and its hooks are
act12_quest_deaths.py's.

A case line is `seq QUEST OPEN KILLER LEFT ORB P0 P1 P2`: LEFT the Council's
count (data +0x34, 1 for the last of them), ORB the Compelling Orb broken
(data +0xc), the rest as act12_quest_deaths.py's, a player's act 1 or 3 and the
book unused. Bits are of the quest's word, and for the Council word 0x12 bit 0
(Khalim's Will done). The answer is `seq STATE BITS0 BITS1 BITS2 NEXT EVENTS
STONES`.
"""
import random

import emu
from _act4_world import BIT_SET, FLAG_BYTES, fmt_bits, parse_bits, run_cli
from act12_quest_deaths import BOSS_ROOM, FAR_ROOM, MONSTER_ID, NEXT_ROOM, Game

# quest: record id, quest word, init, death callback, boss level, boss class
QUESTS = {
    "a3q5": (0x13, 0x15, 0x5BBEB0, 0x5BBC00, 83, 0x159),
    "a3q6": (0x14, 0x16, 0x5BCDC0, 0x5BC8B0, 102, 0xF2),
}
TOWN = {1: 1, 3: 75}
KHALIM = (0x12, 0)
MUTANTS = ("no_near_next_door", "shut_ignored", "no_party", "events_dropped", "killer_ignored", "not_last_credits")


def gen(count, seed):
    """Case lines: a death with three players around, the first in the boss's level."""
    rng = random.Random(seed)
    for seq in range(count):
        quest = rng.choice(tuple(QUESTS))
        word = QUESTS[quest][1]
        players = []
        for index in range(3):
            near = rng.choice((1, 2, 3) if index == 0 else (0, 1, 1, 2, 3))
            theirs = 3 if near else rng.choice((1, 3))
            party = rng.choice((-1, 0, 0, 1))
            bits = [(word, bit) for bit in (0, 1, 4, 11, 13, 15) if rng.random() < 0.12]
            if quest == "a3q5" and rng.random() < 0.3:
                bits.insert(0, KHALIM)
            players.append(f"{near}:{theirs}:{party}:{fmt_bits(bits)}:0")
        killer = rng.choice([-1] + [i for i, p in enumerate(players) if p[0] in "12"])
        yield (f"{seq} {quest} {rng.choice((0, 1, 1, 1))} {killer} {rng.choice((1, 1, 1, 2))} {int(rng.random() < 0.3)} "
               + " ".join(players))


class Act3(Game):
    """game.exe with three players around the Council or Mephisto."""

    def __init__(self, exe=None):
        """Hook act 3's extras over the shared world."""
        super().__init__(exe)
        e = self.e
        e.hook(0x6427F0, lambda e: 2 if e.arg(0) >= 75 else int(e.arg(0) >= 40), 1)
        e.hook(0x544300, lambda e: 0, 3)
        e.hook(0x5B6930, lambda e: 0, 0)

    def die_act3(self, quest, is_open, killer, left, orb, players):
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
        e.mu.mem_write(data, bytes(0x80))
        if quest == "a3q5":
            e.mu.mem_write(data + 0xC, bytes([orb, 1, 1]))
            e.w32(data + 0x34, left)
        e.mu.mem_write(self.record + 9, bytes([is_open]))
        e.w32(self.record, record_id)
        e.w32(self.record + 0xF4, 0)
        e.w32(self.qlist, self.record)
        e.w32(self.game + 0x10F4, self.qlist)
        self.info, self.loops, self.opened, self.events, self.drops = [], [], [], [], 0
        self.room_of = {self.monster: BOSS_ROOM}
        self.level_of = {BOSS_ROOM: level, NEXT_ROOM: level, FAR_ROOM: level}
        for index, text in enumerate(players):
            near, theirs, party, bits, _ = text.split(":")
            self.info.append((int(near), int(theirs), int(party), 0))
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
            words = (KHALIM[0], word) if quest == "a3q5" else (word,)
            bits.append([(w, b) for w in words for b in range(16) if raw[(w * 16 + b) // 8] >> (w * 16 + b) % 8 & 1])
        # Mephisto's stones (data +0x1c) drop after the loops, which run later here.
        stones = e.r32(data + 0x1C) if quest == "a3q6" else 0
        return e.read(self.record + 0xC, 1)[0], bits, sorted(set(self.opened)), sorted(self.events), stones


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line."""
    game = Act3(exe)
    game.near_door = mutant != "no_near_next_door"
    game.parties = mutant != "no_party"
    game.voices = mutant != "events_dropped"
    for text in lines:
        seq, quest, is_open, killer, left, orb, *players = text.split()
        is_open = 1 if mutant == "shut_ignored" else int(is_open)
        killer = -1 if mutant == "killer_ignored" else int(killer)
        left = 1 if mutant == "not_last_credits" else int(left)
        state, bits, opened, events, stones = game.die_act3(quest, is_open, killer, left, int(orb), players)
        yield (f"{seq} {state} " + " ".join(map(fmt_bits, bits)) + " " + (",".join(map(str, opened)) or "-") + " "
               + (",".join(f"{who}.{what}" for who, what in events) or "-") + f" {stones}")


def mutation_check(exe=None):
    """A baseline that credits, opens, speaks and drops, then each mutant must change it."""
    cases = list(gen(3000, 5))
    base = list(answers(cases, exe))
    opened = sum(got.split()[-3] != "-" for got in base)
    spoke = sum(got.split()[-2] != "-" for got in base)
    dropped = sum(got.split()[-1] != "0" for got in base)
    if min(opened, spoke, dropped) < 100:
        raise SystemExit(f"act3_quest_deaths: {opened} difficulties, {spoke} voiced, {dropped} drops")
    print(f"ok: {len(cases)} deaths, {opened} opening a difficulty, {spoke} with events, {dropped} with stones")
    for mutant in MUTANTS:
        wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base))
        if not wrong:
            raise SystemExit(f"act3_quest_deaths: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


if __name__ == "__main__":
    run_cli(__doc__, "act3_quest_deaths.py", gen, answers, mutation_check, "Who the Council's and Mephisto's deaths credit")
