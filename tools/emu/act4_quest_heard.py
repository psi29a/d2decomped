# SPDX-License-Identifier: GPL-3.0-or-later
"""Act 4's heard lines, joins and player marks, by game.exe's own record functions.

    export D2_MPQ_DIR=/path/to/d2
    uv run python act4_quest_heard.py gen 3000 1 > cases.txt
    uv run python act4_quest_heard.py game cases.txt > g.txt
    ../../build/tests/test_act4_quest_heard --cases cases.txt | diff g.txt -
    uv run python act4_quest_heard.py inc 500 1 > ../../tests/act4_quest_heard_cases.inc
    uv run python act4_quest_heard.py --mutation-check

FUN_005b39a0 (The Fallen Angel heard) and FUN_005b4670 (Terror's End heard),
the join FUN_005b5080 and the marks LAB_005b3860 / LAB_005b4560 run for real
on records built by their inits, with FUN_00544350, FUN_00544300,
FUN_00544720, FUN_00545200 and the flag functions under them. Hooked: the
player's data, the skill point add (FUN_006272b0), the chain (+0xf0, the
pointer replaced), Tyrael's portal (FUN_005b45e0, which sets data +0x45 as a
made one does), the sound (FUN_005458e0), the NPC's refresh (FUN_00545780)
and the loop over the players (FUN_005537d0). The oracle itself checks that
Tyrael's 670 and 681, and nothing else, run that loop with the mark callback,
and runs the callback for the speaker; d2d's World runs it for every player
(tests/game/test_act4_quest_marks.cpp).

A case line is one of
    `seq a4q1 said NPC STRING BITS STATE LOG EXPANSION DIFFICULTY`
        -> `seq STATE LOG HEARD GHOST SKILL CHAIN PAID NEWS BITS`
    `seq a4q2 said NPC STRING BITS STATE PORTAL_MADE EXPANSION DIFFICULTY`
        -> `seq STATE HEARD PORTAL BITS`
    `seq a4q2 join BITS EXPANSION DIFFICULTY` -> `seq STATE LOG BITS`
    `seq QUEST mark BITS STATE TOLD_OR_LOG` -> `seq BITS`
BITS is `word.bit,...` or `-`. TOLD_OR_LOG is The Fallen Angel's data +0xc and
Terror's End's log, which pick bit 3 or 4 at state 3.
"""
import random

from _act4_world import CAIN, GHOST, PLAYER_ID, TYRAEL, World, fmt_bits, parse_bits, run_cli

SAID = {"a4q1": 0x5B39A0, "a4q2": 0x5B4670}
JOIN_Q2 = 0x5B5080
MARK = {"a4q1": 0x5B3860, "a4q2": 0x5B4560}
CHAIN = 0x5B38E0
STRINGS = {"a4q1": (670, 675, 676, 671), "a4q2": (681, 684, 685, 20000, 20001, 682)}
NPCS = (TYRAEL, TYRAEL, CAIN, GHOST)
BITS = {"a4q1": [(0x19, b) for b in (0, 1, 2, 3, 4, 5, 13)],
        "a4q2": [(0x1A, b) for b in (0, 2, 3, 4, 6, 7, 8, 9, 13, 15)] + [(0x1C, 0)]}
MUTANTS = ("state_off_by_one", "bit_dropped", "heard_dropped", "no_skill")


def gen(count, seed):
    """Case lines: heard lines, joins and marks."""
    rng = random.Random(seed)
    for seq in range(count):
        quest = rng.choice(("a4q1", "a4q2"))
        kind = rng.choice(("said", "said", "said", "mark") + (("join",) if quest == "a4q2" else ()))
        bits = fmt_bits([one for one in BITS[quest] if rng.random() < 0.25])
        if kind == "join":
            yield f"{seq} a4q2 join {bits} {rng.randrange(2)} {rng.randrange(3)}"
        elif kind == "mark":
            yield f"{seq} {quest} mark {bits} {rng.randrange(0, 5)} {rng.randrange(2)}"
        else:
            npc = rng.choice(NPCS)
            third = rng.randrange(0, 6) if quest == "a4q1" else rng.randrange(2)
            yield (f"{seq} {quest} said {npc} {rng.choice(STRINGS[quest])} {bits} {rng.randrange(0, 6)} {third} "
                   f"{rng.randrange(2)} {rng.randrange(3)}")


class Game:
    """game.exe with the side effects recorded."""

    def __init__(self, exe=None):
        """Hook what the callbacks do besides the record and the flags."""
        self.w = World(exe)
        e = self.w.e
        self.loops, self.skill, self.chains, self.portals = [], 0, 0, 0
        self.qlist = e.alloc(0x40)
        self.game_flags = e.alloc(16)
        self.game_bytes = e.alloc(96)
        e.w32(self.game_flags, self.game_bytes)
        e.w32(self.qlist + 8, 1)
        e.w32(self.qlist + 0xC, self.game_flags)

        def skill(e):
            """FUN_006272b0 (unit, stat 5, value, 0)."""
            if (e.arg(0), e.arg(1), e.arg(3)) != (self.w.player, 5, 0):
                raise SystemExit("act4_quest_heard: an unexpected stat write")
            self.skill += e.arg(2)
            return 0

        def loop(e):
            """FUN_005537d0 (game, context, callback)."""
            self.loops.append(e.arg(1))
            return 0

        def chain(_):
            """The record's +0xf0."""
            self.chains += 1
            return 0

        def portal(_):
            """FUN_005b45e0: a made portal sets data +0x45."""
            self.portals += 1
            e.mu.mem_write(self.w.data + 0x45, b"\x01")
            return 0

        e.hook(0x6272B0, skill, 4)
        e.hook(0x5537D0, loop, 2)
        e.hook(CHAIN, chain, 0)
        e.hook(0x5B45E0, portal, 0)
        e.hook(0x5458E0, lambda e: 0, 0)
        e.hook(0x545780, lambda e: 0, 1)

    def record(self, quest, bits, difficulty, expansion, state):
        """A freshly init'd record with the data block the oracle reads."""
        w = self.w
        w.init(quest)
        w.game_is(difficulty, expansion)
        w.e.w32(w.game + 0x10F4, self.qlist)
        w.e.mu.mem_write(w.data, bytes(0x100))
        w.e.w32(w.record + 0x18, w.data)
        w.set_bits(bits)
        w.byte(0xC, state)

    def said(self, quest, npc, string, bits, state, third, expansion, difficulty):
        """Run the heard callback; `third` is the log (a4q1) or portal made (a4q2)."""
        w, e = self.w, self.w.e
        self.record(quest, bits, difficulty, expansion, state)
        if quest == "a4q1":
            w.byte(0xB, third)
        else:
            e.mu.mem_write(w.data + 0x45, bytes([third]))
        e.mu.mem_write(w.event, bytes(0x40))
        e.w32(w.event, w.game)
        e.w32(w.event + 8, w.npc)
        e.w32(w.event + 0xC, w.player)
        e.mu.mem_write(w.event + 0x14, npc.to_bytes(2, "little"))
        e.mu.mem_write(w.event + 0x18, string.to_bytes(2, "little"))
        self.loops, self.skill, self.chains, self.portals = [], 0, 0, 0
        e.call(SAID[quest], ecx=w.record, edx=w.event)
        told = (npc, string) == (TYRAEL, {"a4q1": 670, "a4q2": 681}[quest])
        if (MARK[quest] in self.loops) != told:
            raise SystemExit(f"act4_quest_heard: {quest} {npc} {string}: the mark loop ran {self.loops}")
        if told:                                        # the loop's callback for the speaker
            self.run_mark(quest)
        data = e.read(w.data, 0x48)
        if quest == "a4q2":
            return [w.byte(0xC), data[0], self.portals], w.bits()
        paid = int(e.r16(w.record + 0x9C) == 1 and e.r32(w.record + 0x1C) == PLAYER_ID)
        news = int(0x5B3940 in self.loops)
        return [w.byte(0xC), w.byte(0xB), data[0x11], data[0x12], self.skill, self.chains, paid, news], w.bits()

    def join(self, bits, expansion, difficulty):
        """FUN_005b5080 on the init'd record."""
        w, e = self.w, self.w.e
        self.record("a4q2", bits, difficulty, expansion, 0)
        e.mu.mem_write(w.event, b"".join(v.to_bytes(4, "little") for v in (w.game, 0, 0, w.player)))
        e.call(JOIN_Q2, ecx=w.record, edx=w.event)
        return [w.byte(0xC), w.byte(0xB)], w.bits()

    def run_mark(self, quest):
        """The mark callback for the player (game in ECX, player in EDX), its record found by FUN_00543640."""
        w, e = self.w, self.w.e
        e.w32(w.record, 0x16 if quest == "a4q1" else 0x17)
        e.w32(self.qlist, w.record)
        e.w32(w.record + 0xF4, 0)
        e.call(MARK[quest], 0, ecx=w.game, edx=w.player)

    def mark(self, quest, bits, state, which):
        """The mark callback for one player (game in ECX, player in EDX)."""
        w, e = self.w, self.w.e
        self.record(quest, bits, 0, 1, state)
        if quest == "a4q1":
            e.mu.mem_write(w.data + 0xC, bytes([which]))
        else:
            w.byte(0xB, which)
        self.run_mark(quest)
        return w.bits()


def answers(lines, exe=None, mutant=None):
    """game.exe's answer to each case line."""
    game = Game(exe)
    for text in lines:
        seq, quest, kind, *rest = text.split()
        if kind == "mark":
            bits = game.mark(quest, parse_bits(rest[0]), int(rest[1]), int(rest[2]))
            yield f"{seq} {fmt_bits(bits[1:] if mutant == 'bit_dropped' else bits)}"
            continue
        if kind == "join":
            values, bits = game.join(parse_bits(rest[0]), int(rest[1]), int(rest[2]))
        else:
            npc, string, bits_text, state, third, expansion, difficulty = rest
            values, bits = game.said(quest, int(npc), int(string), parse_bits(bits_text), int(state), int(third),
                                     int(expansion), int(difficulty))
        if mutant == "state_off_by_one":
            values[0] += 1
        if mutant == "heard_dropped" and kind == "said":
            values[2 if quest == "a4q1" else 1] = 0
        if mutant == "no_skill" and kind == "said" and quest == "a4q1":
            values[4] = 0
        if mutant == "bit_dropped":
            bits = bits[1:]
        yield f"{seq} " + " ".join(map(str, values)) + f" {fmt_bits(bits)}"


def mutation_check(exe=None):
    """A baseline that pays, marks and opens, then each mutant must change it."""
    cases = list(gen(3000, 5))
    base = list(answers(cases, exe))
    paid = sum(1 for case, got in zip(cases, base) if " a4q1 said " in case and got.split()[5] == "2")
    if paid < 5:
        raise SystemExit(f"act4_quest_heard: only {paid} rewards in the run")
    print(f"ok: {len(cases)} heard, join and mark cases, {paid} rewards")
    for mutant in MUTANTS:
        wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base))
        if not wrong:
            raise SystemExit(f"act4_quest_heard: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


if __name__ == "__main__":
    run_cli(__doc__, "act4_quest_heard.py", gen, answers, mutation_check, "Act 4's heard lines, joins and marks")
