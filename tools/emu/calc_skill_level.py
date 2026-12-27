# SPDX-License-Identifier: GPL-3.0-or-later
"""A calc's sklvl(id, at, operand), by game.exe's own FUN_00646c60.

    export D2_MPQ_DIR=/path/to/d2
    uv run python calc_skill_level.py gen 20000 1 > cases.txt
    uv run python calc_skill_level.py game cases.txt > g.txt
    ../../build/tests/test_calc_skill_level --cases cases.txt | diff g.txt -
    uv run python calc_skill_level.py inc 300 1 > ../../tests/calc_skill_level_cases.inc   # the test's fixture
    uv run python calc_skill_level.py --mutation-check

FUN_00646c60 runs for real over its two calls of FUN_00646460 on two planted
Skills rows, nothing hooked and no unit. The operands used are those that read
the row and the level alone: 0..16 (ln, dm, par1..8, lvl), 21 (mana), 22 (mps)
and 42 (usmc). A case line is `seq lvl at op` and the two rows' par1..par8, mana,
lvlmana and manashift (the calling skill's, then the named one's); an answer
`seq direct nested`: FUN_00646460(at) on the caller at lvl, and
sklvl(named, at, op). d2d's side is rules::calc_operand and rules::eval_calc.

Operand 7 (dm78) is read only as `at` at a level of 1 or more: unlike every
other row operand game.exe calls FUN_00645b20 for it with no level test, so
under level 1 it differs from d2d (a level of -6 divides by zero). No shipped
calc names dm78.

Operand 21 (mana) is read with mana and lvlmana of 0 or more: game.exe takes no
minmana floor there, where d2d's operand does (rules::mana_cost), so the two
differ when the formula is under the floor. No shipped calc names mana.
"""
import random
import sys

import emu

SKILL_LEVEL, OPERAND = 0x646C60, 0x646460
DATA_TABLE = 0x744304
ROW_SIZE = 0x23C
CALLER, NAMED = 1, 2                     # the two rows' skill ids
OPERANDS = tuple(range(17)) + (21, 22, 42)
MUTANTS = ("caller_row", "level_not_taken", "swapped_operands")


def gen(count, seed):
    """Levels -3..60 (under 1 included), every pairing of operands, small row values (no 32-bit overflow)."""
    rng = random.Random(seed)

    def row(operand):
        """A row's values; one `mana` (21) reads has no negative cost."""
        pars = [rng.randint(-100, 100) for _ in range(8)]
        low = 0 if operand == 21 else -50
        return pars + [rng.randint(low, 50), rng.randint(low, 50), rng.randrange(0, 7)]

    for seq in range(count):
        lvl = rng.choice((-3, 0, 1, 1, 2, 3, 20, rng.randint(1, 60)))
        at = rng.choice(OPERANDS if lvl >= 1 else tuple(k for k in OPERANDS if k != 7))
        op = rng.choice(tuple(k for k in OPERANDS if k != 7))
        yield " ".join(map(str, [seq, lvl, at, op, *row(at), *row(op)]))


def answers(lines, exe=None, mutant=None):
    """game.exe's `seq direct nested` for each case line."""
    e = emu.Emu(exe=exe)
    table, rows, context = e.alloc(0x1000), e.alloc(3 * ROW_SIZE), e.alloc(0x10)
    e.w32(DATA_TABLE, table)
    e.w32(table + 0xB98, rows)
    e.w32(table + 0xBA0, 3)

    def plant(skill, values):
        """Write one Skills row's params and mana fields."""
        at = rows + skill * ROW_SIZE
        for k, value in enumerate(values[:8]):
            e.w32(at + 0x148 + 4 * k, value & 0xFFFFFFFF)
        e.mu.mem_write(at + 0x188, bytes((values[10],)))
        e.mu.mem_write(at + 0x18A, (values[8] & 0xFFFF).to_bytes(2, "little") + (values[9] & 0xFFFF).to_bytes(2, "little"))

    def signed(value):
        """A 32-bit value as a signed int."""
        value &= 0xFFFFFFFF
        return value - (1 << 32) if value & 0x80000000 else value

    for text in lines:
        seq, lvl, at, op, *values = map(int, text.split())
        plant(CALLER, values[:11])
        plant(NAMED, values[11:])
        direct = signed(e.call(OPERAND, 0, at, CALLER, lvl & 0xFFFFFFFF))
        e.w32(context, 0)                                   # no unit
        e.w32(context + 4, CALLER)
        e.w32(context + 8, lvl & 0xFFFFFFFF)
        named, level_of, take = NAMED, at, op
        if mutant == "caller_row":
            named = CALLER
        if mutant == "swapped_operands" and at != 7:
            level_of, take = op, at
        if mutant == "level_not_taken":
            nested = signed(e.call(OPERAND, 0, take, named, lvl & 0xFFFFFFFF))
        else:
            nested = signed(e.call(SKILL_LEVEL, take, context, ecx=named, edx=level_of))
        yield f"{seq} {direct} {nested}"


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    cases = list(gen(400, 3))
    got = list(answers(cases, exe))
    print("ok: 400 FUN_00646c60 cases")
    for mutant in MUTANTS:
        wrong = sum(a != b for a, b in zip(answers(cases, exe, mutant), got))
        if not wrong:
            raise SystemExit(f"calc_skill_level: mutant {mutant} was not caught")
        print(f"caught: {mutant}: {wrong} cases")


def inc(count, seed, exe=None):
    """Print the test's fixture: game.exe's answers to gen's cases."""
    cases = list(gen(count, seed))
    print(f"// game.exe's FUN_00646c60 (tools/emu/calc_skill_level.py inc {count} {seed}): a case line, then its answer.")
    for case, answer in zip(cases, answers(cases, exe)):
        print(f'    {{ "{case}",\n      "{answer}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers(file, exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
