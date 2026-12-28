# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's next swing of Zeal, Fend and Fury (game.exe 1.14d, cltdofunc 21: FUN_004f4c20).

    uv run python client_next_swing.py [N] [SEED] [--exe game.exe]     # checks the reading, N cases
    uv run python client_next_swing.py --mutation-check [--exe game.exe]

# gaps-runs: FUN_004f4c20

On a hit's action frame: a hit fewer (the skill node's count); with hits left the next unit in reach (FUN_004c5eb0)
is the target, the unit turns to it, its frame goes back by Param2 % (FUN_004c76d0) and the weapon's swing plays at
once (FUN_004ca4c0's id, no delay). None of the start's own sounds come again. d2d: Fight::repeat_hit, restart_swing
(components/game/fight/strike.cpp), tests/game/test_zeal_chain.cpp.
Real: the function, Param2 (FUN_004efc20), the frame and the swing's id. Answered here: the node, the units in reach,
the weapon's class (FUN_00623c20) and the sound (FUN_004b9a00).
"""
import argparse
import random
import sys

import emu
from _mutants import mutant, report

SWINGS = (0, 251, 262, 268, 274, 280, 286)          # rules::sound_ids::kSwing's first classes


def reading(case, back, frame):
    """The result, the frame after and the calls."""
    left, struck = case["left"] - 1, (case["target"] and case["reach"]) or case["first"]
    if not struck:
        return 0, frame, []
    if left <= 0:
        return 1, frame, [("left", 0)]
    if not case["next"]:
        return 0, frame, [("left", left)]
    return 1, (100 - back) * frame // 100, [("left", left), ("turn", 9, 8), ("target", 41), ("sound", SWINGS[case["class"]], True, 0)]


MUTATIONS = (('case["target"] and case["reach"]', 'case["target"]'), (' or case["first"]', ""), ("left <= 0", "left < 0"), ("return 0, frame, [(", "return 1, frame, [("),
             ("(100 - back)", "back"), (', ("sound", SWINGS[case["class"]], True, 0)', ""), ("True, 0)", "True, 6)"), ('("target", 41)', '("target", 40)'))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("count", nargs="?", type=int, default=5000)
    parser.add_argument("seed", nargs="?", type=int, default=7)
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    game, rng, wrong = emu.Emu(options.exe), random.Random(options.seed), 0
    tables, rows = game.alloc(0x1000), game.alloc(0x23C * 3)
    game.w32(tables + 0xB98, rows)
    game.w32(tables + 0xBA0, 3)
    game.w32(0x744304, tables)
    unit, foes = game.alloc(0x200), [game.alloc(0x200) for _ in range(2)]
    for number, foe in enumerate(foes):
        game.w32(foe, 1)
        game.w32(foe + 0xC, 40 + number)
    case, calls, seen = {}, [], []
    reg = game.mu.reg_read

    def look(cur):
        """FUN_004c5eb0: the first look has no struck unit; the second starts from it."""
        return foes[0] if case["first"] and not calls else foes[1] if case["next"] and calls else 0

    for address, args, answer in (
            (0x620250, 1, lambda _: 0x5000), (0x644500, 1, lambda _: 40), (0x6444D0, 1, lambda _: 1),
            (0x463990, 0, lambda _: foes[0] if case["target"] else 0), (0x4C7BD0, 0, lambda _: 5),
            (0x622C40, 3, lambda _: int(case["reach"])), (0x4C5EB0, 5, look), (0x6444A0, 1, lambda _: case["left"]),
            (0x644560, 2, lambda cur: calls.append(("left", cur.arg(1))) or 0), (0x45AE20, 0, lambda _: 8), (0x45ADF0, 0, lambda _: 9),
            (0x649EF0, 4, lambda cur: calls.append(("turn", cur.arg(1), cur.arg(2))) or 0), (0x6445A0, 2, lambda _: 0),
            (0x6445E0, 2, lambda cur: calls.append(("target", cur.arg(1))) or 0), (0x643CE0, 3, lambda _: case["skill"]),
            (0x623C20, 0, lambda _: case["class"]),
            (0x4B9A00, 3, lambda cur: calls.append(("sound", reg(emu.UC_X86_REG_ECX), reg(emu.UC_X86_REG_EDX) == unit, cur.arg(0))) or 0)):
        game.hook(address, answer, args)
    for _ in range(options.count):
        case.update(target=rng.random() < 0.8, reach=rng.random() < 0.7, first=rng.random() < 0.7, next=rng.random() < 0.8,
                    left=rng.randint(1, 6), skill=rng.randrange(3), **{"class": rng.randrange(1, len(SWINGS))})
        back, frame = rng.choice((0, 60, 100, 100, rng.randint(0, 100))), rng.randrange(30)
        game.w32(rows + 0x23C * case["skill"] + 0x14C, back)
        game.w32(unit + 0x44, frame << 8)
        calls.clear()
        result = game.call(0x4F4C20, 3, ecx=unit, edx=case["skill"])
        got = (result, game.r32(unit + 0x44) >> 8, list(calls))
        want = reading(case, back, frame)
        seen.append((dict(case), back, frame, got))
        if got != want:
            wrong += 1
            print("DIFF", case, frame, back, got, want, file=sys.stderr)
    if options.mutation_check and not wrong:
        return report({f"{old!r} -> {new!r}": any(mutant(reading, old, new)(*given) != got for *given, got in seen) for old, new in MUTATIONS})
    print(f"{options.count} cases, {wrong} differ")
    return wrong != 0


if __name__ == "__main__":
    sys.exit(main())
