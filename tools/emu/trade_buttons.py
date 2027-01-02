# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d's trade buttons (C->S 0x4f, FUN_00568060) press by press, for d2d's World to repeat.

    cd tools/emu
    uv run python trade_buttons.py --exe /path/to/game.exe --mutation-check
    uv run python trade_buttons.py --exe /path/to/game.exe --cases ../../tests/trade_buttons_cases.inc

# gaps-runs: FUN_00568060 FUN_00567020 FUN_005679e0

Two players, one asked by the other, press buttons in turn: 2 cancel, 3 answer, 4 accept, 7 take back, 8 gold.
After each press the run keeps both states, both gold offers and whether the exchange (FUN_00567c70) was reached.
FUN_00568060, FUN_00567020 (both accepts back) and FUN_005679e0 (both sides ended) run for real. Hooked, so not
claimed: the lookups (FUN_00554100, FUN_00552f60, FUN_006221a0), the item in hand (FUN_0063c1e0), the purse
(FUN_00625480) and its cap (FUN_00622e70), the backup's making, restoring and freeing (FUN_00566b30, FUN_005678f0,
FUN_00566bf0), the classic quest gate and the pending items (FUN_005b5810, FUN_00597a20: both 0 here), the sends,
the timers, and FUN_00567c70 (trade_accept_check.py runs it), which ends the trade here.

The states 5 and 7 settle to 3, and 9 and up to 0, as FUN_005689d0 takes them (trade_event_0d_handler.py).
Presses are those the client's window makes: 3 only on a request, and 8 only on an open window with no accept up
(FUN_004b9110 sends 7 instead). d2d differs outside them (docs/research/re/player-trade.md).

`--cases` writes the runs tests/game/test_trade_buttons.cpp repeats on d2d's World. The model here is d2d's rule;
`--mutation-check` breaks it one way at a time and each must be caught.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x568060
CANCEL, ANSWER, ACCEPT, TAKE_BACK, GOLD = 2, 3, 4, 7, 8
NONE, ASKING, ASKED, OPEN, ACCEPTED = range(5)
LIMIT = 20000
WRITTEN = 160
MUTANTS = ("cancel_one_side", "asker_answers", "accept_with_hand", "accept_twice", "take_back_one_side", "gold_over_purse_kept",
           "gold_unclamped", "complete_on_one")


def settle(state):
    """The state FUN_005689d0's events leave a transitional one in."""
    if state in (5, 6, 7, 8, 0xB):
        return OPEN
    return NONE if state > ACCEPTED else state


class Rig:
    """The two players' data as FUN_00568060 reads it, and its callees' answers."""

    def __init__(self, exe):
        """Lays the players out and hooks every callee that isn't under test."""
        self.e = emu.Emu(exe)
        e = self.e
        self.game = e.alloc(0x100)
        self.units = [e.alloc(0x100) for _ in range(2)]
        self.data = [e.alloc(0x80) for _ in range(2)]
        self.backups = [e.alloc(0x40) for _ in range(2)]
        self.name = e.alloc(0x10)
        self.purse, self.level, self.hand = [0, 0], [1, 1], 0
        self.completed = False
        for index, unit in enumerate(self.units):
            e.w32(unit + 0xC, index + 1)
            e.w32(unit + 0x60, unit)
            e.w32(self.data[index] + 0x5C, self.backups[index])
        side = self.units.index

        def interaction(m):
            """FUN_00554100: a trade (kind 0) with the other one's id."""
            m.w32(m.arg(1), 0)
            m.w32(m.arg(2), 2 - side(m.arg(0)))
            return 1

        def complete(_m):
            """FUN_00567c70: reached; the exchange ends the trade."""
            self.completed = True
            for data in self.data:
                e.w32(data + 0x50, 0xC)
            return 1

        def cap(m):
            """FUN_00622e70: 10000 gold a level."""
            return self.level[side(m.arg(0))] * 10000

        e.hook(0x554100, interaction, 3)
        e.hook(0x552F60, lambda m: self.units[m.arg(0) - 1], 1)
        e.hook(0x6221A0, lambda m: self.data[side(m.arg(0))], 1)
        e.hook(0x63C1E0, lambda _m: self.hand, 1)
        e.hook(0x625480, lambda m: self.purse[side(m.arg(0))], 3)
        e.hook(0x622E70, cap, 1)
        e.hook(0x567C70, complete, 4)
        e.hook(0x566B30, lambda _m: 1, 0)
        e.hook(0x538830, lambda _m: self.name, 0)
        for address, stack in ((0x597A20, 0), (0x5B5810, 0), (0x5531C0, 1), (0x53CAB0, 0), (0x53CAD0, 0), (0x53CBE0, 1), (0x621000, 2), (0x554190, 1),
                               (0x5678F0, 1), (0x566BF0, 0), (0x55FA40, 0), (0x540E60, 2), (0x5417D0, 4)):
            e.hook(address, lambda _m: 0, stack)

    def play(self, case):
        """One case's presses through the real function: what each left."""
        self.purse, self.level = list(case["purse"]), list(case["level"])
        self.completed = False
        for index, state in enumerate((ASKING, ASKED)):
            self.e.w32(self.data[index] + 0x50, state)
            self.e.w32(self.backups[index] + 0xC, 0)
        out = []
        for who, button, value, hand in case["steps"]:
            self.hand = hand
            self.e.call(FUNC, button, value, ecx=self.game, edx=self.units[who], limit=LIMIT)
            states = [settle(self.e.r32(data + 0x50)) for data in self.data]
            for data, state in zip(self.data, states, strict=True):
                self.e.w32(data + 0x50, state)
            gold = [self.e.r32(backup + 0xC) if state else 0 for backup, state in zip(self.backups, states, strict=True)]
            out.append((*states, *gold, int(self.completed)))
            if NONE in states:
                break
        return out


def model(case, mutant=None):
    """d2d's rule for the same presses (World::trade_command)."""
    states, gold, out = [ASKING, ASKED], [0, 0], []
    for who, button, value, hand in case["steps"]:
        other, ended, done = 1 - who, False, False
        if button == CANCEL:
            ended = True
        elif button == ANSWER:
            if states[who] == ASKED or mutant == "asker_answers":
                states = [OPEN, OPEN]
            else:
                ended = True
        elif button == ACCEPT and (states[who] == OPEN or (mutant == "accept_twice" and states[who] == ACCEPTED)) and (not hand or mutant == "accept_with_hand"):
            again = states[who] == ACCEPTED
            states[who] = ACCEPTED
            done = ended = states[other] == ACCEPTED or again or mutant == "complete_on_one"
        elif button == TAKE_BACK:
            sides = [who] if mutant == "take_back_one_side" else [0, 1]
            for side in sides:
                states[side] = OPEN if states[side] == ACCEPTED else states[side]
        elif button == GOLD:
            if value > case["purse"][who] and mutant != "gold_over_purse_kept":
                ended = True
            else:
                room = max(case["level"][other] * 10000 - case["purse"][other], 0)
                gold[who] = value if mutant == "gold_unclamped" else min(value, room)
        if ended:
            states, gold = [NONE, NONE], [0, 0]
            if mutant == "cancel_one_side" and button == CANCEL:
                states[other] = OPEN
        out.append((*states, *gold, int(done)))
        if NONE in states:
            break
    return out


def make_case(rng):
    """Up to 12 presses the window can make, by either player."""
    case = {"purse": [rng.choice((0, 500, 9000, 10000, 20000)) for _ in range(2)], "level": [rng.choice((1, 2, 5)) for _ in range(2)], "steps": []}
    for index in range(2):
        case["purse"][index] = min(case["purse"][index], case["level"][index] * 10000)
    for _ in range(12):
        states = model(case)[-1][:2] if case["steps"] else (ASKING, ASKED)
        if NONE in states:
            break
        who = rng.randrange(2)
        if OPEN not in states and ACCEPTED not in states:
            who = 1 if rng.random() < 0.9 else who
            button = rng.choice((ANSWER,) * 12 + (CANCEL, ACCEPT, TAKE_BACK))
        else:
            button = rng.choice((ACCEPT,) * 5 + (TAKE_BACK,) * 2 + ((GOLD,) * 6 if ACCEPTED not in states else ()) + ((CANCEL,) if rng.random() < 0.3 else ()))
        purse = case["purse"][who]
        value = rng.choice((0, purse // 2, purse, purse, rng.randrange(purse + 1), purse + 1 if rng.random() < 0.3 else purse)) if button == GOLD else 0
        case["steps"].append((who, button, value, int(button == ACCEPT and rng.random() < 0.2)))
    return case


def row(case, result):
    """A case and what game.exe did with it, as the test's table has them."""
    steps = " ".join(f"{who} {button} {value} {hand}" for who, button, value, hand in case["steps"][:len(result)])
    after = " ".join(" ".join(map(str, step)) for step in result)
    return f'{{ {{ {case["purse"][0]}, {case["purse"][1]} }}, {{ {case["level"][0]}, {case["level"][1]} }}, "{steps}", "{after}" }},\n'


def main():
    """Runs the cases, the mutants, and writes the test's table."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--count", type=int, default=4000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--cases", help="write the test's table here")
    args = parser.parse_args()
    if hashlib.sha256(Path(args.exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit("not the stock 1.14d game.exe")
    rng = random.Random(args.seed)
    cases = [make_case(rng) for _ in range(args.count)]
    rig = Rig(args.exe)
    results = [rig.play(case) for case in cases]
    for case, result in zip(cases, results, strict=True):
        if model(case) != result:
            raise SystemExit(f"FAIL {case}\n  game.exe {result}\n  d2d's   {model(case)}")
    completed = sum(result[-1][4] for result in results)
    print(f"ok: {len(cases)} trades of {sum(map(len, results))} presses, {completed} completed")
    if args.mutation_check:
        for mutant in MUTANTS:
            if all(model(case, mutant) == result for case, result in zip(cases, results, strict=True)):
                raise SystemExit(f"mutant {mutant} not caught")
        print(f"mutation check ok: {len(MUTANTS)} caught")
    if args.cases:
        header = "// Written by tools/emu/trade_buttons.py --cases: game.exe's FUN_00568060, press by press.\n"
        Path(args.cases).write_text(header + "".join(row(case, result) for case, result in list(zip(cases, results, strict=True))[:WRITTEN]))


if __name__ == "__main__":
    main()
