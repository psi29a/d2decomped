# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the order FUN_00626e10 pushes a stat list's entries up when it is hung on a wearer, in stock game.exe 1.14d.

    export D2_MPQ_DIR=/home/gui/Projects/d2decomped/dev/data
    uv run python stats_hang_order.py [--mutation-check]

FUN_00626e10 (the unit at +0x5c, the list to hang, the active flag) is the
hang FUN_00627910 does for FUN_0055c2c0 (a worn item) and for an item
socketed in another (docs/research/re/skills.md "Item stats"). It runs for
real over a wearer's list (extended, flag 0x80000000), the holder's and a
gem's, each on a fake unit whose +0x5c is the list; FUN_00626920 (the push up
the parents) runs for real too, FUN_006250b0 (the add) and FUN_006266c0 are
hooked and logged, and no MPQ is read (stats_propagate.py's rig).

Claims, each against a Python model written from the disassembly:
  1. A list hung on a wearer pushes each of its entries up in array order,
     smallest key first, each through the whole chain of parents (the wearer's list and what
     it hangs on) before the next entry.
  2. A gem's list hung on a holder already hung on the wearer pushes only the
     gem's entries, after the holder's, through the holder and the wearer's
     lists.
  3. A holder hung with the gem's keys already in its array pushes one
     merged, key-sorted sequence.
--mutation-check breaks the model one way at a time and requires each to fail.
"""
import argparse
import random
import sys

import _stats_world as sw
import stats_propagate as sp
from _stats_world import EXPANDED, L, Mismatch, require

HANG = 0x626E10
MUTATIONS = ("reverse-order", "chain-major", "gem-not-pushed", "unmerged", "skip-last")
mutation = None


def mut(name):
    """True while the model carries this deliberate defect."""
    return mutation == name


def unit_of(w, lst):
    """A fake unit whose +0x5c is the list."""
    unit = w.m.alloc(0x100)
    w.m.w32(unit + 0x5C, lst)
    w.m.w32(unit, 4)
    return unit


def make_list(w, entries, parent=0):
    """An extended list holding `entries` (sorted key, value) in its +0x48 array."""
    image = L()
    image.f[0x10] = EXPANDED
    image.f[0x34] = parent
    image.f[0x08] = 4
    image.arr["exp"] = list(entries)
    image.cap["exp"] = 32
    return w.install(image)


def model_hang(w, entries, above, ctx):
    """FUN_00626e10(.., on=1): FUN_00626920's adds per entry, as logged.

    `entries` (sorted key, value) and `above` (the lists the hung one sits
    under, nearest first) come from what the harness built before the run,
    not from emulated memory afterwards, so a wrong link or array shows.
    """
    entries = list(entries)
    if mut("reverse-order"):
        entries.reverse()
    if mut("skip-last"):
        entries = entries[:-1]
    per_entry = [[("add", cur, key, value, w.row(key >> 16), ctx) for cur in above] for key, value in entries]
    if mut("chain-major"):
        return [item for column in zip(*per_entry, strict=True) for item in column] if per_entry else []
    return [item for group in per_entry for item in group]


def hang(w, wearer_list, lst, ctx):
    """Run FUN_00626e10 for real; returns its add log."""
    unit = unit_of(w, wearer_list)
    w.m.w32(lst + 0x44, ctx)
    value, _ = w.run(HANG, unit, lst, 1, nstack=3)
    return [entry for entry in w.log if entry[0] == "add"]


def setup(rig, rng):
    """Fresh rows (no derived stats, adds only) and masks that stop no push."""
    w = rig.w
    w.models.clear()
    w.clear_rows()
    for index in range(sw.ROWS):
        w.set_row(index, b04=0, b51=0, b52=0)
    w.set_masks(0, 0, 0)
    return w


def keys(rng, count, taken=()):
    """`count` sorted unique keys over stats 1..60, not in `taken`."""
    pool = [(stat << 16) | layer for stat in range(1, 60) for layer in range(2) if (stat << 16 | layer) not in taken]
    return sorted(rng.sample(pool, count))


def entries_of(rng, ks):
    """(key, value) pairs; values nonzero so every add is logged."""
    return [(key, rng.choice((1, 5, 100, 0xFFFFFFFF, rng.randrange(1, 1 << 32)))) for key in ks]


def check(rig, rng):
    """One round of the three claims on random lists."""
    w = setup(rig, rng)
    ctx = rng.randrange(1, 1 << 32)
    depth = rng.randrange(1, 4)
    wearer = make_list(w, [])
    parents = wearer
    up = [wearer]                                  # the lists above a hung one, nearest first
    for _ in range(depth - 1):
        parents = make_list(w, [], parents)
        up.insert(0, parents)
    holder_keys = keys(rng, rng.randrange(1, 6))
    gem_keys = keys(rng, rng.randrange(1, 4), holder_keys)
    holder_entries = entries_of(rng, holder_keys)
    gem_entries = entries_of(rng, gem_keys)

    holder = make_list(w, holder_entries)          # claim 1: the holder alone
    got = hang(w, parents, holder, ctx)
    want = model_hang(w, holder_entries, up, ctx)
    require(got == want, f"claim 1 differs:\n  got  {got!r}\n  want {want!r}")
    rig.cases += 1

    gem = make_list(w, gem_entries)                # claim 2: a gem on the hung holder
    got = hang(w, holder, gem, ctx)
    want = model_hang(w, gem_entries, [holder, *up], ctx)
    if mut("gem-not-pushed"):
        want = want[:0]
    require(got == want, f"claim 2 differs:\n  got  {got!r}\n  want {want!r}")
    rig.cases += 1

    merged = sorted(holder_entries + gem_entries)  # claim 3: the gem already in the holder's array
    both = make_list(w, merged)
    got = hang(w, parents, both, ctx)
    want = model_hang(w, merged, up, ctx)
    require(got == want, f"claim 3 differs:\n  got  {got!r}\n  want {want!r}")
    order = holder_entries + gem_entries if mut("unmerged") else merged     # one sequence by key, not the holder's then the gem's
    first = up[0]
    require([entry[2] for entry in got if entry[1] == first] == [key for key, _ in order], "claim 3: not pushed as one key-sorted sequence")
    rig.cases += 1


def run_all(seed, rounds):
    """Run the rounds; returns the case count."""
    rng = random.Random(seed)
    sw.INSTRUCTION_LIMIT = 400000
    rig = sp.Rig(False)
    for _ in range(rounds):
        check(rig, rng)
    return rig.cases


def main():
    """Run the oracle, or with --mutation-check require every model defect to be caught."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mutation-check", action="store_true", help="break the model on purpose and require failures")
    options = parser.parse_args()
    if options.mutation_check:
        run_all(1, 6)                                # unmutated baseline: a setup or emulator error fails here, uncounted
        for name in MUTATIONS:
            mutation = name
            try:
                run_all(1, 6)
            except Mismatch:
                print(f"caught: {name}")
                continue
            sys.exit(f"mutation {name} was not caught")
        print(f"ok: {len(MUTATIONS)} model mutations caught")
        return
    print(f"ok: {run_all(1, 300)} hang-order cases (entry order, gem after holder, merged list)")


if __name__ == "__main__":
    main()
