# SPDX-License-Identifier: GPL-3.0-or-later
"""Act 4's quest lines and "!", by game.exe's own record functions.

    export D2_MPQ_DIR=/path/to/d2
    uv run python act4_quest_offers.py gen 3000 1 > cases.txt
    uv run python act4_quest_offers.py game cases.txt > g.txt
    ../../build/tests/test_act4_quest_offers --cases cases.txt | diff g.txt -
    uv run python act4_quest_offers.py inc 500 1 > ../../tests/act4_quest_offers_cases.inc
    uv run python act4_quest_offers.py --mutation-check

The records are built by their own inits (FUN_005b3780 a4q0, FUN_005b42b0
a4q1, FUN_005b54c0 a4q2). The talk callbacks FUN_005b3bb0 (The Fallen Angel)
and FUN_005b4790 (Terror's End) run for real with FUN_00543790 on the
game's own message blocks and state tables, FUN_005452c0 on the record's
rewarded list; the "!" callbacks FUN_005b37f0 and FUN_005b4450 run for
real. Hooked: the player's data (FUN_006221a0), the init's allocation and
the client's line add (FUN_006612f0), whose string and kind are compared.
Flag bits are game.exe's FUN_0065c360 / FUN_0065c310.

A case line is `seq init QUEST`, or `seq QUEST talk|alert NPC BITS OPEN STATE
EXPANSION DIFFICULTY PAID`. BITS is `word.bit,...`; PAID puts the player in
the record's rewarded list. A talk answers `seq string:greet ...` in the
block's order, an alert `seq 0|1`, an init `seq STATE LOG WORD`.
"""
import random

from _act4_world import ADD_LINE, CAIN, GHOST, PLAYER_ID, TYRAEL, World, fmt_bits, parse_bits, run_cli

TALK = {"a4q1": 0x5B3BB0, "a4q2": 0x5B4790}
ALERT = {"a4q1": 0x5B37F0, "a4q2": 0x5B4450}
NPCS = (TYRAEL, CAIN, GHOST, 265)
BITS = {"a4q1": [(0x19, b) for b in (0, 1, 5, 13, 14)],
        "a4q2": [(0x1A, b) for b in (0, 6, 7, 8, 9, 13, 15)] + [(0x1C, 0)]}
MUTANTS = ("greet_flipped", "first_line_dropped", "open_ignored", "alert_flipped")


def gen(count, seed):
    """Case lines: the three inits, then random talks and alerts."""
    rng = random.Random(seed)
    for seq, quest in enumerate(("a4q0", "a4q1", "a4q2")):
        yield f"{seq} init {quest}"
    for seq in range(3, count):
        quest = rng.choice(("a4q1", "a4q2"))
        kind = rng.choice(("talk", "talk", "alert"))
        bits = [one for one in BITS[quest] if rng.random() < 0.25]
        yield (f"{seq} {quest} {kind} {rng.choice(NPCS)} {fmt_bits(bits)} {rng.choice((0, 1, 1, 1))} "
               f"{rng.randrange(0, 6)} {rng.randrange(2)} {rng.randrange(3)} {int(rng.random() < 0.15)}")


class Game:
    """game.exe with the line add recorded."""

    def __init__(self, exe=None):
        """Hook FUN_006612f0 (the list, string and kind pushed)."""
        self.w = World(exe)
        self.lines = []

        def add(e):
            """One line the client is told."""
            self.lines.append((e.arg(1) & 0xFFFF, e.arg(2)))
            return 0

        self.w.e.hook(ADD_LINE, add, 3)

    def init(self, quest):
        """State, log and quest word after the init."""
        self.w.init(quest)
        return self.w.byte(0xC), self.w.byte(0xB), self.w.e.r32(self.w.record + 0xE0)

    def ask(self, quest, kind, npc, bits, is_open, state, expansion, difficulty, paid):
        """Run the talk or the alert callback."""
        w, e = self.w, self.w.e
        w.init(quest)
        w.game_is(difficulty, expansion)
        w.set_bits(bits)
        w.byte(9, is_open)
        w.byte(0xC, state)
        if paid:
            e.w32(w.record + 0x1C, PLAYER_ID)
            w.byte(0x9C, 1)
        e.w32(w.npc + 4, npc)
        if kind == "alert":
            return e.call(ALERT[quest], w.flags, w.flags, ecx=w.record, edx=npc) & 0xFF
        e.mu.mem_write(w.event, b"".join(v.to_bytes(4, "little") for v in (w.game, 0, w.npc, w.player)))
        self.lines = []
        e.call(TALK[quest], ecx=w.record, edx=w.event)
        return list(self.lines)


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line."""
    game = Game(exe)
    for text in lines:
        fields = text.split()
        seq = fields[0]
        if fields[1] == "init":
            state, log, word = game.init(fields[2])
            yield f"{seq} {state} {log} {word}"
            continue
        quest, kind, npc, bits, is_open, state, expansion, difficulty, paid = fields[1:]
        got = game.ask(quest, kind, int(npc), parse_bits(bits), 1 if mutant == "open_ignored" else int(is_open),
                       int(state), int(expansion), int(difficulty), int(paid))
        if kind == "alert":
            yield f"{seq} {got ^ int(mutant == 'alert_flipped')}"
        else:
            if mutant == "first_line_dropped":
                got = got[1:]
            yield f"{seq}" + "".join(f" {s}:{int((k == 0) != (mutant == 'greet_flipped'))}" for s, k in got)


def mutation_check(exe=None):
    """A baseline that says something, then each mutant must change it."""
    cases = list(gen(1500, 5))
    base = list(answers(cases, exe))
    if base[:3] != ["0 0 0 24", "1 1 0 25", "2 0 0 26"]:
        raise SystemExit(f"act4_quest_offers: inits {base[:3]}")
    talked = sum(":" in line for line in base)
    if talked < 100:
        raise SystemExit(f"act4_quest_offers: only {talked} talks say a line")
    print(f"ok: {len(cases)} init, talk and alert cases, {talked} with lines")
    for mutant in MUTANTS:
        wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base))
        if not wrong:
            raise SystemExit(f"act4_quest_offers: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


if __name__ == "__main__":
    run_cli(__doc__, "act4_quest_offers.py", gen, answers, mutation_check, "Act 4's quest lines and \"!\"")
