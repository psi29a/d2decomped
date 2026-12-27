# SPDX-License-Identifier: GPL-3.0-or-later
"""The recharging shrines' effects, by game.exe's own FUN_005828e0, LAB_00582860 and LAB_005828a0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python shrine_recharge.py inc > ../../tests/shrine_recharge_cases.inc   # the test's fixture
    uv run python shrine_recharge.py [--mutation-check]

Codes 1 (life and mana), 2 (life) and 3 (mana). Hooked, their arguments
checked: the stat getter FUN_00625480 (6 life, 8 mana), the maxima FUN_00625d10
and FUN_00625d60 and the stat adder FUN_006272b0. Life and mana under, at and
over their maxima, negative and past a byte: the stats after. d2d's
rules::shrine_recharge answers the same (tests/test_shrine_recharge.cpp).
"""
# gaps-runs: 0x5828e0 0x582860 0x5828a0
import itertools
import sys

import emu

SHRINES = {1: 0x5828E0, 2: 0x582860, 3: 0x5828A0}
MUTANTS = ("raise_only", "codes_swapped", "both_life")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"shrine_recharge: {what}")


def cases():
    """(code, life, max life, mana, max mana): each stat under, at and over its maximum."""
    for code, maximum, off_life, off_mana in itertools.product(SHRINES, (256, 25600, 25601, 0x3FFFFF00), (-512, -1, 0, 1, 512), (-512, -1, 0, 1, 512)):
        yield code, maximum + off_life, maximum, maximum // 2 + off_mana, maximum // 2


def observe(exe=None):
    """Each case with game.exe's (life, mana) after."""
    e = emu.Emu(exe=exe)
    player, ctx = e.alloc(0x100), e.alloc(0x10)
    e.w32(ctx + 8, player)
    stats, maxima = {}, {}

    def get(e):
        """FUN_00625480(player, stat, 0)."""
        need((e.arg(0), e.arg(2)) == (player, 0), "get args")
        return stats[e.arg(1)] & 0xFFFFFFFF

    def add(e):
        """FUN_006272b0(player, stat, delta, 0)."""
        need((e.arg(0), e.arg(3)) == (player, 0), "add args")
        delta = e.arg(2)
        stats[e.arg(1)] += delta - (1 << 32) if delta >> 31 else delta
        return 0

    def top(stat):
        """A maximum's getter."""
        def hook(e):
            need(e.arg(0) == player, "maximum of another unit")
            return maxima[stat]
        return hook

    e.hook(0x625480, get, 3)
    e.hook(0x625D10, top(6), 1)
    e.hook(0x625D60, top(8), 1)
    e.hook(0x6272B0, add, 4)
    for case in cases():
        code, life, max_life, mana, max_mana = case
        stats.update({6: life, 8: mana})
        maxima.update({6: max_life, 8: max_mana})
        e.call(SHRINES[code], ecx=ctx)
        yield case, (stats[6], stats[8])


def model(case, mutant=None):
    """The reading: each stat the code names is set to its maximum, down too."""
    code, life, max_life, mana, max_mana = case
    if mutant == "codes_swapped":
        code = {1: 1, 2: 3, 3: 2}[code]
    fill = max if mutant == "raise_only" else lambda _old, top: top
    if code in (1, 2):
        life = fill(life, max_life)
    if code == 3 and mutant == "both_life":
        life = max_life
    if code in (1, 3):
        mana = fill(mana, max_mana)
    return life, mana


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args not in ([], ["--mutation-check"], ["inc"]):
        sys.exit(__doc__)
    seen = list(observe(exe))
    wrong = [(case, got, model(case)) for case, got in seen if got != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    if args == ["inc"]:
        print("// game.exe's recharging shrines (tools/emu/shrine_recharge.py inc): code, life, max, mana, max; life and mana after.")
        for case, got in seen:
            print("    { " + ", ".join(map(str, case + got)) + " },")
        return
    print(f"ok: {len(seen)} recharge cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
