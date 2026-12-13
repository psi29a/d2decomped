# SPDX-License-Identifier: GPL-3.0-or-later
"""The facing a populated monster starts with, from game.exe's own room population.

    uv run python spawn_facing.py [first_seed [last_seed]]

A real game and act (monsters.py new_game / act_of), every room of each level brought up
(FUN_0061b730), then each room's pass (FUN_0052d0f0) as monsters.py runs it. FUN_00555230's
two exits (0x5554a8, 0x5554dd, ESI the unit) record each monster unit it makes; once the
room's pass is over, its path's facing (+0x64) and goal (+0x65) are read. The path is
allocated zeroed (FUN_00649d00) and the first mode's request has a zero direction
(FUN_005a7e60), so the expectation is 0 / 0 for every one.

Line per level and seed: `seed S level L made N facings {F/G: count, ...}`. Exits 1 when a level
makes no monster or one isn't at 0 / 0.
"""
import sys
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESI

import drlg
import monsters

LEVELS = (2, 3, 8, 17, 41, 79, 107)


def facings(e, seed, lid):
    g = monsters.new_game(e, seed, 0)
    act = monsters.act_of(e, g, lid, drlg.act_of(lid))
    lvl = drlg.find_level(e, e.r32(act + 0x48), lid)
    if not lvl:
        raise SystemExit(f"spawn_facing: level {lid} not built")
    made = []

    def on_exit(mu, addr, size, _):
        unit = mu.reg_read(UC_X86_REG_ESI)
        if unit and e.r32(unit) == 1:
            made.append(unit)

    hooks = [e.mu.hook_add(UC_HOOK_CODE, on_exit, begin=a, end=a) for a in (0x5554A8, 0x5554DD)]
    rooms = set()
    room = e.r32(lvl + 0x10)
    while room:
        e.call(0x61B730, ecx=room)
        rooms.add(room)
        room = e.r32(room + 0x24)
    seen = Counter()
    try:
        room1 = e.call(0x61A180, act)
        while room1:
            if e.r32(room1 + 0x10) in rooms:
                del made[:]
                e.call(0x52D0F0, ecx=g, edx=room1)
                for unit in made:
                    path = e.r32(unit + 0x2C)
                    now, goal = e.read(path + 0x64, 2)
                    seen[(now, goal)] += 1
            room1 = e.r32(room1 + 0x7C)
    finally:
        for hook in hooks:
            e.mu.hook_del(hook)
    return seen


def main():
    if len(sys.argv) > 3:
        raise SystemExit("usage: spawn_facing.py [first_seed [last_seed]]")
    first = int(sys.argv[1], 0) if len(sys.argv) > 1 else 1
    last = int(sys.argv[2], 0) if len(sys.argv) > 2 else first + 4
    if last < first:
        raise SystemExit("spawn_facing: last_seed is before first_seed")
    e = drlg.boot()
    failed = False
    for seed in range(first, last + 1):
        for lid in LEVELS:
            seen = facings(e, seed, lid)
            body = ", ".join(f"{now}/{goal}: {count}" for (now, goal), count in sorted(seen.items()))
            print(f"seed {seed} level {lid} made {sum(seen.values())} facings {{{body}}}", flush=True)
            failed |= not seen or set(seen) != {(0, 0)}
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
