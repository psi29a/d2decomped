# SPDX-License-Identifier: GPL-3.0-or-later
"""A well on one pet, by game.exe's own FUN_005856a0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python well_pet_cure.py [--mutation-check]

Hooked, their arguments checked: the life getter FUN_00625480 (stat 6), the
maximum FUN_00625d10, the stat setter FUN_00627260, the state list
FUN_006256b0, its removal FUN_006277e0 / FUN_00626cd0 and the curses
FUN_00578c20. Every combination of life under, at and over the maximum, the
poison and freeze lists and a curse, on 6 maxima: the life written, the
drink's flag (the caller's byte) and the states removed. d2d's Fight::cure
(tests/game/test_cure_pets.cpp) reads the same.
"""
# gaps-runs: 0x5856a0
import itertools
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX

WELL_PET = 0x5856A0
MUTANTS = ("states_count", "over_is_set", "freeze_kept")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"well_pet_cure: {what}")


def observe(exe=None):
    """Each case with game.exe's (life written or None, flag, states removed, curses asked)."""
    e = emu.Emu(exe=exe)
    pet, flag = e.alloc(0x100), e.alloc(8)
    lists = {2: e.alloc(0x10), 1: e.alloc(0x10)}
    now, removed, freed, written, cursed = {}, [], [], [], []

    def life(e):
        """FUN_00625480: stat 6 of the pet."""
        need((e.arg(0), e.arg(1), e.arg(2)) == (pet, 6, 0), "life args")
        return now["life"]

    def state(e):
        """FUN_006256b0: the state's list, or none."""
        need(e.arg(0) == pet and e.arg(1) in (1, 2), "state args")
        return lists[e.arg(1)] if e.arg(1) in now["states"] else 0

    def remove(e):
        """FUN_006277e0: the list off the pet."""
        need(e.arg(0) == pet, "removal unit")
        removed.append(next(key for key, value in lists.items() if value == e.arg(1)))
        return 0

    e.hook(0x625480, life, 3)
    e.hook(0x625D10, lambda e: now["max"], 1)
    e.hook(0x627260, lambda e: written.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3))) or 0, 4)
    e.hook(0x6256B0, state, 2)
    e.hook(0x6277E0, remove, 2)
    e.hook(0x626CD0, lambda e: freed.append(e.arg(0)) or 0, 1)
    e.hook(0x578C20, lambda e: cursed.append(e.mu.reg_read(UC_X86_REG_ECX)) or 1, 0)

    for maximum, under, poison, freeze in itertools.product((1, 256, 25600, 25601, 1 << 20, 0x7FFFFF00), (-1, 0, 1), (0, 1), (0, 1)):
        now.update(max=maximum, life=maximum - under, states={k for k, on in ((2, poison), (1, freeze)) if on})
        for items in (removed, freed, written, cursed):
            items.clear()
        e.mu.mem_write(flag, b"\0")
        e.call(WELL_PET, pet, flag)
        need(cursed == [pet], f"curses {cursed}")
        need(freed == [lists[key] for key in removed], f"freed {freed}")
        need(all(w[:2] == (pet, 6) and w[3] == 0 for w in written), f"written {written}")
        yield (maximum, under, poison, freeze), (written[0][2] if written else None, e.read(flag, 1)[0], tuple(removed))


def model(case, mutant=None):
    """The reading, line for line."""
    maximum, under, poison, freeze = case
    short = under > 0 or (mutant == "over_is_set" and under < 0)
    states = tuple(k for k, on in ((2, poison), (1, freeze and mutant != "freeze_kept")) if on)
    return (maximum if short else None, int(short or (mutant == "states_count" and bool(states))), states)


def main():
    """Run game.exe against the reading; with --mutation-check, each mutant must be caught."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    got = list(observe(exe))
    wrong = [(case, seen) for case, seen in got if seen != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(got)} well-on-a-pet cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(seen != model(case, mutant) for case, seen in got)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
