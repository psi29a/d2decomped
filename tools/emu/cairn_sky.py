# SPDX-License-Identifier: GPL-3.0-or-later
"""The Cairn Stones' lightning: missile do 17 (FUN_005af240) run for real with its drop
(FUN_005a9820) and the range getters (FUN_0064a380, FUN_0064a3b0), on the row values of
Missiles.txt `cairnstones` (Range 300, Param1 40, Param2 2, Param3 17).

    D2_GAME_EXE=/path/to/game.exe .venv/bin/python cairn_sky.py [--mutation-check]
    D2_GAME_EXE=/path/to/game.exe .venv/bin/python cairn_sky.py inc   # tests/cairn_sky_cases.inc

For every frame passed (0..299) and several missile subtiles it compares which frames drop a
missile, where (FUN_0059fa30's start subtile) and the mask FUN_0064cb30 is asked with, against
the rule d2d ports (Fight::missile_tick). Hooked: the owner, room, position, skill / level
getters, the collision (always clear), the maker, the portal (Param4 -1) and FUN_005ae1f0.
--mutation-check: three wrong readings must each differ.
"""
import pathlib
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EDX

MASK = 0xFFFFFFFF
RANGE, PARAM1, PARAM2, PARAM3 = 300, 40, 2, 17
SPOTS = ((5000, 5000), (25123, 5631), (40, 40))


def game_frames(e):
    """{(x, y, passed): (to_x, to_y)} for the frames game.exe drops a missile on."""
    cur, made, asked = {}, [], []

    def ret(value):
        """A hook answering `value`."""
        return lambda _e: value

    e.hook(0x552fd0, ret(0x1000), 0)
    e.hook(0x620bb0, ret(0x2000), 1)
    e.hook(0x45adf0, lambda _e: cur["x"], 0)
    e.hook(0x45ae20, lambda _e: cur["y"], 0)
    e.hook(0x64a280, ret(0), 1)
    e.hook(0x64a210, ret(1), 1)
    e.hook(0x5ae1f0, ret(1), 0)

    def collide(e):
        """FUN_0064cb30: records the mask, answers clear."""
        asked.append(e.arg(3) & 0xFFFF)
        return 0

    def make(e):
        """FUN_0059fa30: records the params block's start subtile."""
        params = e.mu.reg_read(UC_X86_REG_EDX)
        made.append((e.s32(params + 0x14), e.s32(params + 0x18)))
        return 0

    e.hook(0x64cb30, collide, 4)
    e.hook(0x59fa30, make, 0)
    table, rows, unit, data = e.alloc(0x1000), e.alloc(0x200), e.alloc(0x200), e.alloc(0x40)
    e.w32(0x744304, table)
    e.w32(table + 0xb64, rows)
    e.w32(table + 0xb6c, 1)
    e.mu.mem_write(rows + 0x18, (289).to_bytes(2, "little"))
    for offset, value in ((0x38, PARAM1), (0x3c, PARAM2), (0x40, PARAM3), (0x44, -1)):
        e.w32(rows + offset, value)
    e.mu.mem_write(rows + 0x96, RANGE.to_bytes(2, "little"))
    e.w32(unit, 3)
    e.w32(unit + 0x14, data)
    e.mu.mem_write(data + 0xe, RANGE.to_bytes(2, "little"))
    frames = {}
    for x, y in SPOTS:
        cur.update(x=x, y=y)
        for passed in range(RANGE):
            e.mu.mem_write(data + 0x10, (RANGE - passed).to_bytes(2, "little"))
            made.clear()
            asked.clear()
            e.call(0x5af240, ecx=1, edx=unit)
            if made:
                if asked != [5]:
                    raise RuntimeError(f"FUN_0064cb30 asked with {asked}, not mask 5")
                frames[x, y, passed] = made[0]
    return frames


def rand(seed, bound):
    """FUN_0045c3e0 on a [low, high] seed."""
    if bound < 1:
        return 0
    value = seed[0] * 0x6AC690C5 + seed[1]
    seed[0], seed[1] = value & MASK, (value >> 32) & MASK
    return seed[0] % bound


def rule(low_gate=PARAM1, seed_passed=True, reach=PARAM3 - 1):
    """d2d's rule; the arguments are the mutants' changes."""
    frames = {}
    for x, y in SPOTS:
        for passed in range(RANGE):
            left = RANGE - passed
            if left < RANGE - PARAM1 and left > low_gate and passed % PARAM2 == 0:
                seed = [x + (passed if seed_passed else 0), 666]
                to_x = x + rand(seed, 2 * reach) - reach
                frames[x, y, passed] = (to_x, y + rand(seed, 2 * reach) - reach)
    return frames


def main():
    """Compare game.exe's drops (FUN_005af240) with the rule, or write the test's cases."""
    e = emu.Emu()
    frames = game_frames(e)
    if sys.argv[1:] == ["inc"]:
        x, y = SPOTS[2]
        lines = ["// Written by tools/emu/cairn_sky.py inc: game.exe's drops for the missile at subtile (40, 40).",
                 "// { frames passed, to subtile x, to subtile y }"]
        lines += [f"{{ {passed}, {to[0]}, {to[1]} }},"
                  for (spot_x, spot_y, passed), to in sorted(frames.items()) if (spot_x, spot_y) == (x, y)]
        out = pathlib.Path(__file__).resolve().parents[2] / "tests" / "cairn_sky_cases.inc"
        out.write_text("\n".join(lines) + "\n")
        return
    if frames != rule():
        raise SystemExit("cairn_sky: game.exe and the rule differ")
    print(f"ok: {len(SPOTS) * RANGE} frames, {len(frames)} drops agree")
    if "--mutation-check" in sys.argv:
        for name, mutant in (("low gate", rule(low_gate=PARAM1 - 2)), ("seed", rule(seed_passed=False)),
                             ("reach", rule(reach=PARAM3))):
            if mutant == frames:
                raise SystemExit(f"cairn_sky: mutant not caught: {name}")
            print(f"caught: {name}")


if __name__ == "__main__":
    main()
