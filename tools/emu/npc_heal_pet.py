# SPDX-License-Identifier: GPL-3.0-or-later
"""A healer on one pet or merc, by game.exe's own FUN_00578ca0 with the curse walk FUN_00578c20.

    export D2_MPQ_DIR=/path/to/d2
    uv run python npc_heal_pet.py [--mutation-check]

Hooked, their arguments checked: the life getter FUN_00625480 (stat 6), the
maximum FUN_00625d10, the stat setter FUN_00627260, the unit's state
FUN_00639df0, the curse flag FUN_0063a460, the state list FUN_006256b0 and its
removal FUN_006277e0 / FUN_00626cd0. The state count is planted in the data
tables (DataTables +0xc4). Every combination of life under, at and over the
maximum, the poison and freeze lists, and random curse walks: the life
written, the caller's flag and the lists removed, in order. d2d's healer
cures pets in Fight::cure (PR #1329); this checks game.exe alone.
"""
# gaps-runs: 0x578ca0 0x578c20
import itertools
import random
import sys

import emu

HEAL_PET = 0x578CA0
TABLES = 0x744304
STATES = 24
MUTANTS = ("states_dont_count", "over_is_set", "freeze_first", "unflagged_removed", "listless_counts")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"npc_heal_pet: {what}")


def cases():
    """(max, under, on states, curse states, states with a list)."""
    rng = random.Random(3)
    for maximum, under, poison, freeze in itertools.product((1, 25600, 0x7FFFFF00), (-1, 0, 1), (0, 1), (0, 1)):
        for _ in range(60):
            density = rng.choice((0.0, 0.1, 0.5))
            on = frozenset(s for s in range(3, STATES) if rng.random() < density)
            cursed = frozenset(s for s in range(3, STATES) if rng.random() < 0.5)
            listed = frozenset(s for s in on if rng.random() < 0.8)
            lists = listed | {k for k, hit in ((2, poison), (1, freeze)) if hit}
            yield maximum, under, on, cursed, frozenset(lists)


def observe(exe=None):
    """Each case with game.exe's (life written or None, flag, lists removed)."""
    e = emu.Emu(exe=exe)
    pet, flag, tables = e.alloc(0x100), e.alloc(8), e.alloc(0x1000)
    e.w32(tables + 0xC4, STATES)
    e.w32(TABLES, tables)
    handles = {s: e.alloc(8) for s in range(STATES)}
    now, removed, freed, written = {}, [], [], []

    def life(e):
        """FUN_00625480: the pet's life."""
        need((e.arg(0), e.arg(1), e.arg(2)) == (pet, 6, 0), "life args")
        return now["life"]

    def on(e):
        """FUN_00639df0: whether the state is on."""
        need(e.arg(0) == pet, "state unit")
        return int(e.arg(1) in now["on"])

    def listed(e):
        """FUN_006256b0: the state's stat list, or none."""
        need(e.arg(0) == pet, "list unit")
        return handles[e.arg(1)] if e.arg(1) in now["lists"] else 0

    def remove(e):
        """FUN_006277e0: the list off the pet, recorded."""
        need(e.arg(0) == pet, "removal unit")
        removed.append(next(s for s, h in handles.items() if h == e.arg(1)))
        return 0

    e.hook(0x625480, life, 3)
    e.hook(0x625D10, lambda e: now["max"], 1)
    e.hook(0x627260, lambda e: written.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3))) or 0, 4)
    e.hook(0x639DF0, on, 2)
    e.hook(0x63A460, lambda e: int(e.arg(0) in now["cursed"]), 1)
    e.hook(0x6256B0, listed, 2)
    e.hook(0x6277E0, remove, 2)
    e.hook(0x626CD0, lambda e: freed.append(e.arg(0)) or 0, 1)

    for case in cases():
        maximum, under, states, cursed, lists = case
        now.update(max=maximum, life=maximum - under, on=states, cursed=cursed, lists=lists)
        for items in (removed, freed, written):
            items.clear()
        e.mu.mem_write(flag, b"\0")
        e.call(HEAL_PET, pet, flag)
        need(freed == [handles[s] for s in removed], f"freed {freed}")
        need(all(w[:2] == (pet, 6) and w[3] == 0 for w in written), f"written {written}")
        yield case, (written[0][2] if written else None, e.read(flag, 1)[0], tuple(removed))


def model(case, mutant=None):
    """The reading, line for line: life first, the curses in state order, then poison, then freeze."""
    maximum, under, states, cursed, lists = case
    short = under > 0 or (mutant == "over_is_set" and under < 0)
    flagged = states if mutant == "unflagged_removed" else states & cursed
    curses = [s for s in sorted(flagged) if s in lists]
    tail = [k for k in ((1, 2) if mutant == "freeze_first" else (2, 1)) if k in lists]
    counted = bool(curses or tail) and mutant != "states_dont_count"
    if mutant == "listless_counts" and flagged:
        counted = True
    return maximum if short else None, int(short or counted), tuple(curses + tail)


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
    wrong = [(case, seen, model(case)) for case, seen in got if seen != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(got)} healer-on-a-pet cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(seen != model(case, mutant) for case, seen in got)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
