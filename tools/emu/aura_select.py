# SPDX-License-Identifier: GPL-3.0-or-later
"""A right skill set to an aura: when it first pulses (game.exe 1.14d).

    uv run python aura_select.py [N] [SEED] [--exe game.exe]     # checks the reading, N cases
    uv run python aura_select.py inc [N] [SEED] [--exe game.exe] # tests/aura_select_cases.inc: frame, new, immediate, level, perdelay, cast, next
    uv run python aura_select.py --mutation-check [--exe game.exe]

# gaps-runs: FUN_005701b0 FUN_0056ff10

FUN_005701b0 (ECX unit, EDX hand; skill, item) puts the old right aura's state and pulse (unit event 8) away and hands
the new skill to FUN_0056ff10: an aura (Skills +4 & 0x20) with a level casts at once when `immediate` (+5 & 0x80), else
only its state goes on with stats 0x15e / 0x15f; its next pulse is then armed either way (FUN_0056cda0, real too).
Answered here: the unit's skill nodes and level, its states and stat lists, the calc, the events and the message.
"""
import argparse
import random
import sys

import emu
from _mutants import mutant, report

ROW, STATES = 0x23C, 8
NODE = 0x5000                      # a skill's node, answered as NODE + its id


def signed(word):
    return word - 0x100000000 if word & 0x80000000 else word


class Rig:
    def __init__(self, exe):
        self.game = game = emu.Emu(exe)
        tables = game.alloc(0x1000)
        self.rows, self.server, self.unit = game.alloc(ROW * 4), game.alloc(0x100), game.alloc(0x200)
        for offset, value in ((0xB98, self.rows), (0xBA0, 4), (0xC4, STATES)):
            game.w32(tables + offset, value)
        game.w32(0x744304, tables)
        game.w32(self.unit, 1)                                  # no player: no line 0xdab message
        self.calls, self.case = [], {}
        say, reg = self.calls.append, game.mu.reg_read
        game.hook(0x639DF0, lambda _: 0, 2)
        game.hook(0x639DB0, lambda cur: say(("state", cur.arg(1), cur.arg(2))) or 0, 3)
        game.hook(0x6439B0, lambda _: NODE + reg(emu.UC_X86_REG_EDX), 1)
        game.hook(0x6439F0, lambda _: NODE + reg(emu.UC_X86_REG_EDX), 0)
        game.hook(0x6201D0, lambda _: NODE + self.case["old"], 1)
        game.hook(0x643CE0, lambda cur: cur.arg(0) - NODE, 3)
        game.hook(0x643C50, lambda cur: say(("right", cur.arg(1))) or 0, 3)
        game.hook(0x643B00, lambda _: 0, 5)
        game.hook(0x6442A0, lambda _: self.case["level"], 3)
        game.hook(0x554010, lambda _: self.server, 0)
        game.hook(0x6256B0, lambda cur: 0x7000 + cur.arg(1), 2)
        game.hook(0x6277E0, lambda _: 0, 2)
        game.hook(0x626CD0, lambda cur: say(("free", cur.arg(0) - 0x7000)) or 0, 1)
        for address, args in ((0x6252D0, 2), (0x6260D0, 2), (0x6260F0, 2)):
            game.hook(address, lambda _: 0, args)
        game.hook(0x626E10, lambda _: 0, 3)
        game.hook(0x627150, lambda cur: say(("stat", cur.arg(1), cur.arg(2))) or 0, 4)
        game.hook(0x56F7F0, lambda cur: say(("cast", cur.arg(0), cur.arg(1))) or 1, 5)
        game.hook(0x646CA0, lambda _: self.case["perdelay"] & 0xFFFFFFFF, 4)
        game.hook(0x540E60, lambda cur: say(("drop", cur.arg(0), signed(cur.arg(1)))) or 0, 2)
        game.hook(0x5417D0, lambda cur: say(("file", cur.arg(0), cur.arg(1))) or 0, 4)

    def run(self, case):
        self.case = case
        self.calls.clear()
        for skill, (aura, immediate) in enumerate(case["rows"]):
            row = self.rows + ROW * skill
            self.game.w32(row + 4, aura * 0x20 | immediate * 0x8000)
            self.game.w32(row + 0x80, skill + 1)                # its aurastate
        self.game.w32(self.server + 0xA8, case["frame"])
        self.game.call(0x5701B0, case["new"], 0xFFFFFFFF, ecx=self.unit, edx=0)
        return list(self.calls)


def next_pulse(frame, perdelay):
    period = max(perdelay, 5)
    return int((frame + period - 1) / period) * period + 1


def reading(case):
    old, new, level = case["old"], case["new"], case["level"]
    calls = [("right", new)]
    if case["rows"][old][0]:
        calls += [("free", old + 1), ("state", old + 1, 0), ("drop", 8, -1)]
    aura, immediate = case["rows"][new]
    if aura and level > 0:
        calls += [("cast", new, level)] if immediate else [("state", new + 1, 1), ("stat", 0x15E, new), ("stat", 0x15F, level)]
        calls += [("drop", 8, -1), ("file", 8, next_pulse(case["frame"], case["perdelay"]))]
    return calls


MUTATIONS = (
    (next_pulse, "max(perdelay, 5)", "max(perdelay, 6)"), (next_pulse, "* period + 1", "* period"), (next_pulse, "+ period - 1)", "+ period)"),
    (reading, 'case["rows"][old][0]', "True"), (reading, '("drop", 8, -1)]\n    aura', '("drop", 9, -1)]\n    aura'), (reading, "aura and level > 0", "aura"),
    (reading, "aura and level > 0", "level > 0"), (reading, "if immediate else", "if not immediate else"), (reading, '("stat", 0x15F, level)', '("stat", 0x15F, 1)'))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    frozen = options.args[:1] == ["inc"]
    numbers = [int(value) for value in options.args[frozen:]]
    count, seed = (numbers + [100 if frozen else 2000 if options.mutation_check else 20000, 7][len(numbers):])[:2]
    rng, rig, wrong = random.Random(seed), Rig(options.exe), 0
    seen = []
    for _ in range(count):
        case = {"rows": [(int(rng.random() < 0.8), int(rng.random() < 0.4)) for _ in range(4)], "old": rng.randrange(4), "new": rng.randrange(4),
                "level": rng.choice((0, 1, 1, 20)), "perdelay": rng.choice((0, 5, 50, 50, 50, rng.randint(1, 200))),
                "frame": rng.choice((rng.randrange(3000), rng.randrange(60) * 50 + rng.randrange(3)))}
        got = rig.run(case)
        seen.append((case, got))
        if got != reading(case):
            wrong += 1
            print("DIFF", case, got, reading(case), file=sys.stderr)
        if frozen:
            aura, immediate = case["rows"][case["new"]]
            filed = [call[2] for call in got if call[0] == "file"]
            cast = int(any(call[0] == "cast" for call in got))
            print(f"{{ {case['frame']}, {aura}, {immediate}, {case['level']}, {case['perdelay']}, {cast}, {filed[0] if filed else 0} }},")
    if options.mutation_check and not wrong:
        return report({f"{within.__name__}: {old!r} -> {new!r}": any(mutant(reading, old, new, within)(case) != got for case, got in seen)
                       for within, old, new in MUTATIONS})
    if not frozen:
        print(f"{count} cases, {wrong} differ")
    return wrong != 0


if __name__ == "__main__":
    sys.exit(main())
