# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Chain Lightning's ItemEffect bolt is made (srvdofunc 151, FUN_005ca260), run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python chain_lightning_proc.py --mutation-check

FUN_005ca260 and the FUN_0056ecb0 it calls run for real, on Chain Lightning's row. The unit's target
(FUN_00553540), the units' path x / y (FUN_006488c0 / FUN_00648900), calc1 (FUN_00646ca0), the missile's data
(FUN_0064a710) and the maker (FUN_0059fa30) are hooked; the maker's 0x5c-byte request is read.

Checked: with a target, the request's flags are 0x21, its start [5] / [6] and its target [7] / [8] are both the
target's subtile (the caster's + (target - caster)), no target unit [3]; with no target, no missile.

Not covered: FUN_0059fa30 (a target on the start moves to start + (1, 1): docs/research/re/missiles.md), what
the bolt hits, how FUN_005fda80 picks the effect.
"""
# gaps-runs: 005ca260
import random
import sys

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

import drlg
import emu

DO = 0x5CA260
CHAIN_LIGHTNING = 53
MUTANTS = ("starts_at_caster", "offset_reversed", "aims_past_target")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"chain_lightning_proc: {what}")


def run(e, game, unit, target, paths, spots, has_target):
    """One do: its return and the missile request (flags, unit [3], [5], [6], [7], [8])."""
    seen = {"request": None}

    def coordinate(axis):
        """A path getter."""
        def get(e):
            """The path's x or y."""
            return spots[paths.index(e.arg(0))][axis]
        return get

    def target_of(e):
        """FUN_00553540: the unit's target."""
        need((e.arg(0), e.arg(1)) == (game, unit), "target args")
        return target if has_target else 0

    def make(e):
        """FUN_0059fa30: record the request."""
        params = e.mu.reg_read(UC_X86_REG_EDX)
        seen["request"] = tuple(e.r32(params + 4 * k) for k in (0, 3, 5, 6, 7, 8))
        return 0x7000

    e.hook(0x553540, target_of, 2)
    e.hook(0x6488C0, coordinate(0), 1)
    e.hook(0x648900, coordinate(1), 1)
    e.hook(0x646CA0, lambda e: 4, 4)
    e.hook(0x64A710, lambda e: 0, 2)
    e.hook(0x59FA30, make, 0)
    done = e.call(DO, CHAIN_LIGHTNING, 1, ecx=game, edx=unit, limit=2_000_000)
    need(e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "the do did not return")
    return done, seen["request"]


def model(spots, has_target, mutant=None):
    """The reading: with no target there's no aim, so no missile; else start and target on the target."""
    if not has_target:
        return 0, None
    caster, aim = spots
    start = aim
    if mutant == "starts_at_caster":
        start = caster
    if mutant == "offset_reversed":
        start = (2 * caster[0] - aim[0], 2 * caster[1] - aim[1])
    end = (aim[0] + 1, aim[1]) if mutant == "aims_past_target" else aim
    return 1, (0x21, 0, start[0], start[1], end[0], end[1])


def main():
    """Run the cases, then the mutants."""
    e = drlg.boot()
    game, unit, target = (e.alloc(0x200) for _ in range(3))
    paths = [e.alloc(0x100), e.alloc(0x100)]
    for one, path in ((unit, paths[0]), (target, paths[1])):
        spot = e.view("unit", one)
        spot.type, spot.path = int(one == target), path   # a player's proc at a monster
    e.hook(0x625480, lambda e: 0, 3)                   # the caster's stat 0x13
    rand = random.Random(151)
    cases = [(((rand.randrange(100, 900), rand.randrange(100, 900)), (rand.randrange(100, 900), rand.randrange(100, 900))), k % 8 != 0)
             for k in range(200)]
    results = [run(e, game, unit, target, paths, spots, has_target) for spots, has_target in cases]
    differ = sum(result != model(spots, has_target) for (spots, has_target), result in zip(cases, results))
    need(differ == 0, f"{differ} of {len(cases)} cases differ")
    print(f"ok: {len(cases)} FUN_005ca260 requests as the reading says")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            caught = sum(result != model(spots, has_target, mutant) for (spots, has_target), result in zip(cases, results))
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught} cases)")


if __name__ == "__main__":
    main()
