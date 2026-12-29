# SPDX-License-Identifier: GPL-3.0-or-later
"""A Shadow's max life by its skill level (game.exe 1.14d, do 49's FUN_005d6cf0), for rules::shadow_life.

    uv run python shadow_life.py [N] [SEED] [--exe game.exe]     # tests/shadow_life_cases.inc: life, Param1, level, its life
    uv run python shadow_life.py --mutation-check [--exe game.exe]

# gaps-runs: FUN_005d6cf0

Real: the function, its percent (FUN_00483360). Answered here: the life read (FUN_00625d10), the sets of stats 7 and 6
(both must be the same) and the stat list, none given, which ends it (pet_skill_stats.py has the list's half).
"""
import argparse

import emu
from _game_world import signed
from _mutants import mutant, report


def percent(value, times, over):
    """FUN_00483360 on these inputs: the value above 0x100000 is divided first; each product wraps at 32 bits."""
    if value > 0x100000:
        return signed(value // over * times)
    product = signed(value * times)
    return abs(product) // over * (-1 if product < 0 else 1)


def model(life, param, level):
    return life + percent(life, (level - 1) * param, 100) if level > 1 else life


MUTATIONS = (("level > 1", "level > 0 and level != 2"), ("(level - 1) * param", "level * param"), ("life + percent", "percent"), ("(level - 1) * param, 100", "(level - 1) * 15, 100"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("count", nargs="?", type=int, default=200)
    parser.add_argument("seed", nargs="?", type=int, default=7)
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    game = emu.Emu(options.exe)
    unit, record, tables, skills = game.alloc(0x200), game.alloc(0x23C), game.alloc(0x1000), game.alloc(0x23C * 2)
    game.w32(0x744304, tables)
    game.w32(tables + 0xB98, skills)
    game.w32(tables + 0xBA0, 2)
    case, sets, seen = {}, [], []
    game.hook(0x625D10, lambda _: case["life"], 1)
    game.hook(0x627260, lambda _: sets.append((game.arg(1), game.arg(2))) or 0, 4)
    game.hook(0x6251F0, lambda _: 0, 5)
    state = options.seed

    def draw(below):
        nonlocal state
        state = (state * 0x41C64E6D + 12345) & 0x7FFFFFFF
        return (state >> 8) % below

    for number in range(options.count):
        case.update(life=draw((2000, 0x100000, 0x200000)[number % 3]) + 1, param=(15, draw(40))[number % 2], level=draw((4, 60)[number // 2 % 2]))
        sets.clear()
        game.w32(skills + 0x23C + 0x148, case["param"])
        game.call(0x5D6CF0, unit, record, 1, case["level"], regs={"esi": unit})
        if case["level"] < 2:
            assert not sets
            life = case["life"]
        else:
            assert [stat for stat, _ in sets] == [7, 6] and sets[0][1] == sets[1][1], sets
            life = (sets[0][1] ^ 0x80000000) - 0x80000000
        assert model(case["life"], case["param"], case["level"]) == life, (case, life)
        seen.append((case["life"], case["param"], case["level"], life))
        if options.mutation_check:
            continue
        print(f'{{ {case["life"]}, {case["param"]}, {case["level"]}, {life} }},')

    if options.mutation_check:
        raise SystemExit(report({f"{old} -> {new}": any(mutant(model, old, new)(*given) != life for *given, life in seen) for old, new in MUTATIONS}))


if __name__ == "__main__":
    main()
