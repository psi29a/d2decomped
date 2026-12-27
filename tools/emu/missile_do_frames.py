# SPDX-License-Identifier: GPL-3.0-or-later
"""On which frames of a missile's life its server do acts, by game.exe's own code.

    D2_MPQ_DIR=... .venv/bin/python missile_do_frames.py [--mutation-check]
    D2_MPQ_DIR=... .venv/bin/python missile_do_frames.py inc   # tests/missile_do_frames_cases.inc

Runs do 10 (FUN_005aea60), 14 (FUN_005aef70), 15 (FUN_005af030), 25 (FUN_005af880), 26
(FUN_005af980), 27 (FUN_005afa30), 28 (FUN_005afb80), 29 (FUN_005afd70) and 33 (FUN_005afec0)
once a frame over a whole Range, frames left counting down from it (FUN_005ae1f0, hooked, takes
one after each do), the real FUN_0064a3b0 reading the frames passed. A do "acts" on a frame it
reaches its effect: the missile maker (FUN_0059fa30, FUN_0056ede0), the curse (FUN_0056d810),
the area record (FUN_005a89a0) or the stat write (FUN_00627260). do 10 / 25's spots are compared
too. Made-up row values; the calcs (FUN_00646ca0), owner, position and collision are hooked.
--mutation-check: the frames counted from 1 (a missile's age in d2d), one frame off, must differ
for every do.
"""
import pathlib
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EDX

MASK = 0xFFFFFFFF
RANGE, EVERY, RADIUS, LOW, HIGH, AT = 30, 4, 5, 3, 25, (40, 40)
DOS = {10: 0x5aea60, 14: 0x5aef70, 15: 0x5af030, 25: 0x5af880, 26: 0x5af980, 27: 0x5afa30,
       28: 0x5afb80, 29: 0x5afd70, 33: 0x5afec0}
ONCE = 9   # do 29 / 33: Param1, the one frame they heal on


def harness(e):
    """Hook what the dos ask of the world; returns the list each effect is appended to, the masks the
    collision (FUN_0064cb30) was asked with, and what it answers."""
    hits, asked, wall = [], [], [0]

    def ret(value):
        """A hook answering `value`."""
        return lambda _e: value

    def act(value=0):
        """A hook recording that the do reached its effect."""
        def hook(_e):
            """Records it."""
            hits.append(None)
            return value
        return hook

    def make(e):
        """FUN_0059fa30: records the params block's start subtile."""
        params = e.mu.reg_read(UC_X86_REG_EDX)
        hits.append((e.s32(params + 0x14), e.s32(params + 0x18)))
        return 0

    def collide(e):
        """FUN_0064cb30: records the mask asked, answers `wall`."""
        asked.append(e.arg(3) & 0xFFFF)
        return wall[0]

    def calc(e):
        """FUN_00646ca0 by the formula asked: 1 the radius, 2 the frequency."""
        return {1: RADIUS, 2: EVERY}.get(e.arg(1), 1)

    for address, value, nstack in ((0x552fd0, 0x1000, 0), (0x620bb0, 0x2000, 1), (0x45adf0, AT[0], 0),
                                   (0x45ae20, AT[1], 0), (0x64a280, 1, 1), (0x64a210, 1, 1), (0x64a730, 0, 1),
                                   (0x5541b0, 0, 0), (0x625480, 0, 3), (0x625d10, 100 << 8, 1),
                                   (0x625d60, 100 << 8, 1), (0x621e40, 0, 3), (0x5ae1f0, 1, 0),
                                   (0x56bad0, 0, 5), (0x64a710, 0, 2)):
        e.hook(address, ret(value), nstack)
    e.hook(0x646ca0, calc, 4)
    e.hook(0x64cb30, collide, 4)
    e.hook(0x59fa30, make, 0)
    e.hook(0x56ede0, act(), 5)
    e.hook(0x56d810, act(), 3)
    e.hook(0x5a89a0, act(), 3)
    e.hook(0x627260, act(), 4)
    return hits, asked, wall


def frames(e, hits, asked, wall):
    """{do: {frames passed: spot or None}} for the frames each do acts on. For do 10 / 25 also checks
    the mask asked (5, 0x45) and that a set one makes nothing."""
    table, rows, skills = e.alloc(0x1000), e.alloc(0x200), e.alloc(0x500)
    e.w32(0x744304, table)
    e.w32(table + 0xb64, rows)
    e.w32(table + 0xb6c, 1)
    e.w32(table + 0xb98, skills)
    e.w32(table + 0xba0, 4)
    for offset, value in ((0x138, 1), (0x13c, 2)):
        e.w32(skills + 0x23c + offset, value)
    unit, data = e.alloc(0x200), e.alloc(0x40)
    e.w32(unit, 3)
    e.w32(unit + 0x14, data)
    e.mu.mem_write(data + 0xe, RANGE.to_bytes(2, "little"))
    found = {}
    for do, address in DOS.items():
        row = {0x38: EVERY, 0x3c: EVERY, 0x40: 0, 0x44: 0, 0x48: 0}
        if do in (27, 28):
            row = {0x38: EVERY, 0x3c: RADIUS, 0x40: LOW, 0x44: HIGH, 0x48: 0}
        if do in (29, 33):
            row[0x38] = ONCE
        e.mu.mem_write(rows, bytes(0x1a4))
        e.mu.mem_write(rows + 0x18, (1).to_bytes(2, "little"))
        for offset, value in row.items():
            e.w32(rows + offset, value)
        found[do] = {}
        for passed in range(RANGE):
            e.mu.mem_write(data + 0x10, (RANGE - passed).to_bytes(2, "little"))
            hits.clear()
            asked.clear()
            e.call(address, ecx=1, edx=unit)
            if hits:
                found[do][passed] = hits[0]
                if do in (10, 25):
                    if asked != [5 if do == 10 else 0x45]:
                        raise RuntimeError(f"do {do}: FUN_0064cb30 asked with {asked}")
                    wall[0] = 1
                    hits.clear()
                    e.call(address, ecx=1, edx=unit)
                    wall[0] = 0
                    if hits:
                        raise RuntimeError(f"do {do}: a missile made on a blocked spot")
    return found


def rand(seed, bound):
    """FUN_0045c3e0 on a [low, high] seed."""
    if bound < 1:
        return 0
    value = seed[0] * 0x6AC690C5 + seed[1]
    seed[0], seed[1] = value & MASK, (value >> 32) & MASK
    return seed[0] % bound


def rule(first=0):
    """d2d's rule (Fight::missile_tick); `first` 1 is the mutant counting its age."""
    found = {do: {} for do in DOS}
    for frame in range(RANGE):
        passed = frame + first
        for do in DOS:
            if do in (29, 33):
                due = passed == ONCE
            elif do == 28:
                due = LOW < passed < HIGH and passed % EVERY == 0
            else:
                due = passed % EVERY == 0
            if not due:
                continue
            spot = None
            if do in (10, 25):
                seed = [AT[0] + passed, 666]
                reach = RADIUS - 1
                x = AT[0] + rand(seed, 2 * reach) - reach
                spot = (x, AT[1] + rand(seed, 2 * reach) - reach)
            found[do][frame] = spot
    return found


def main():
    """Compare game.exe's frames with the rule, or write the test's cases."""
    e = emu.Emu()
    game = frames(e, *harness(e))
    # Only do 10 / 25's spots are the claim; the other makers' positions are their own.
    game = {do: {passed: spot if do in (10, 25) else None for passed, spot in got.items()} for do, got in game.items()}
    if sys.argv[1:] == ["inc"]:
        lines = ["// Written by tools/emu/missile_do_frames.py inc: the frames passed on which game.exe's do acts,",
                 "// Range 30, frequency 4; do 28 between 3 and 25; do 29 / 33 on 9; do 10 / 25 radius 5 at (40, 40).",
                 "// { do, frames passed, to subtile x, to subtile y }"]
        for do, got in game.items():
            for passed, spot in got.items():
                x, y = spot or (0, 0)
                lines.append(f"{{ {do}, {passed}, {x}, {y} }},")
        out = pathlib.Path(__file__).resolve().parents[2] / "tests" / "missile_do_frames_cases.inc"
        out.write_text("\n".join(lines) + "\n")
        return
    want = rule()
    wrong = [do for do in DOS if game[do] != want[do]]
    if wrong:
        raise SystemExit("\n".join(f"do {do}: game {sorted(game[do])} rule {sorted(want[do])}" for do in wrong))
    print(f"ok: {len(DOS)} dos over {RANGE} frames, {sum(map(len, game.values()))} acting frames agree")
    if "--mutation-check" in sys.argv:
        off = rule(first=1)
        same = [do for do in DOS if off[do] == game[do]]
        if same:
            raise SystemExit(f"missile_do_frames: one frame off not caught for do {same}")
        print("caught: one frame off, every do")


if __name__ == "__main__":
    main()
