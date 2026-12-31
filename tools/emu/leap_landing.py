# SPDX-License-Identifier: GPL-3.0-or-later
"""Leap's landing (FUN_005d9a10, game.exe 1.14d): the clicked point pulled back into range, then three
tries, the first with a free spot, a clear line and within range.

    export D2_MPQ_DIR=/path/to/data                        # its bin/game.exe
    uv run python leap_landing.py                          # game.exe against this file's model
    uv run python leap_landing.py --mutation-check         # and the mutants of the model it catches
    uv run python leap_landing.py --dump > ../../tests/leap_landing_cases.inc   # what d2d replays

# gaps-runs: 005d9a10, 006417f0

Run natively: FUN_005d9a10 and FUN_006417f0 (the AI distance). Hooked: the caster's subtile
(FUN_006488c0 / FUN_00648900), the range calc (FUN_00646ca0), the room (FUN_00620bb0, FUN_00463740),
the sizes (FUN_00620510, FUN_00649180), the free spot (FUN_0064e7b0), its collision test
(FUN_0064d910) and the line to it (FUN_00645910).

Case lines (tests/game/test_leap_landing_cases.cpp):
    caster_x caster_y point_x point_y range  then per try: outcome dx dy | asked | landing
outcome 0: no free spot; 1: one at the try + (dx, dy); 2: that one fails FUN_0064d910; 3: no line to it.
asked: the points FUN_0064e7b0 was asked for, `x,y`; landing: `x,y` or `none`.
"""
import random
import sys

import emu

LANDING = 0x5D9A10
TABLES_PTR = 0x744304
MUTANTS = ("no_pull_back", "floor_division", "no_side_clamp", "sides_swapped", "one_try", "range_ignored", "line_ignored",
           "blocked_ignored")


def signed32(value):
    """A 32-bit word as signed."""
    return value - (1 << 32) if value & 0x80000000 else value


class Machine:
    """game.exe with a made player, a skill row and the map's answers per try."""

    def __init__(self):
        """Hooks around FUN_005d9a10."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        e.w32(tables + 0xB98, e.alloc(0x23C))
        e.w32(tables + 0xBA0, 1)
        e.w32(TABLES_PTR, tables)
        self.unit = e.alloc(0x100)
        e.w32(self.unit + 0x2C, e.alloc(0x40))
        self.point = e.alloc(8)

        def free_spot(em):
            """FUN_0064e7b0: the case's spot for this try."""
            spot = em.arg(1)
            x, y = signed32(em.r32(spot)), signed32(em.r32(spot + 4))
            self.asked.append((x, y))
            outcome, dx, dy = self.tries[len(self.asked) - 1]
            self.outcome = outcome
            if outcome == 0:
                return 0
            em.w32(spot, (x + dx) & 0xFFFFFFFF)
            em.w32(spot + 4, (y + dy) & 0xFFFFFFFF)
            return 1

        e.hook(0x6488C0, lambda em: self.caster[0] & 0xFFFFFFFF, 1)
        e.hook(0x648900, lambda em: self.caster[1] & 0xFFFFFFFF, 1)
        e.hook(0x646CA0, lambda em: self.range & 0xFFFFFFFF, 4)
        e.hook(0x620BB0, lambda em: 1, 1)
        e.hook(0x463740, lambda em: 1, 1)
        e.hook(0x620510, lambda em: 2, 1)
        e.hook(0x649180, lambda em: 2, 1)
        e.hook(0x64E7B0, free_spot, 5)
        e.hook(0x64D910, lambda em: int(self.outcome == 2), 5)
        e.hook(0x645910, lambda em: int(self.outcome != 3), 6)

    def run(self, case):
        """FUN_005d9a10 on one case: the points asked and the landing."""
        caster_x, caster_y, point_x, point_y, self.range, self.tries = case
        e = self.e
        self.caster, self.asked = (caster_x, caster_y), []
        e.w32(self.point, point_x & 0xFFFFFFFF)
        e.w32(self.point + 4, point_y & 0xFFFFFFFF)
        found = e.call(LANDING, self.unit, 1, self.point, self.point + 4, regs={"eax": 0})
        spot = (signed32(e.r32(self.point)), signed32(e.r32(self.point + 4))) if found else None
        return tuple(self.asked), spot


def cdiv(a, b):
    """C's division, toward zero."""
    quotient = abs(a) // abs(b)
    return quotient if (a < 0) == (b < 0) else -quotient


def distance(dx, dy):
    """FUN_006417f0 (and rules::ai_distance)."""
    dx, dy = abs(dx), abs(dy)
    return (min(dx, dy) + 2 * max(dx, dy)) // 2


def model(case, mutant):
    """The reading of FUN_005d9a10, with a mutant."""
    caster_x, caster_y, x, y, reach, tries = case
    span = max(distance(x - caster_x, y - caster_y), 1)
    if reach < span and mutant != "no_pull_back":
        divide = (lambda a, b: a // b) if mutant == "floor_division" else cdiv
        x = divide((x - caster_x) * reach, span) + caster_x
        y = divide((y - caster_y) * reach, span) + caster_y

    def held(step):
        """A side step held to -2..2."""
        return step if mutant == "no_side_clamp" else -2 if step < -1 else 2 if step > 1 else step

    side_x, side_y = held(y - caster_y), held(caster_x - x)
    if mutant == "sides_swapped":
        side_x, side_y = -side_x, -side_y
    points = [(x, y), (x + side_x, y + side_y), (x - side_x, y - side_y)]
    asked = []
    for (try_x, try_y), (outcome, dx, dy) in zip(points[:1 if mutant == "one_try" else 3], tries):
        asked.append((try_x, try_y))
        if outcome == 0 or (outcome == 2 and mutant != "blocked_ignored") or (outcome == 3 and mutant != "line_ignored"):
            continue
        spot = (try_x + dx, try_y + dy)
        if mutant == "range_ignored" or distance(spot[0] - caster_x, spot[1] - caster_y) <= reach:
            return tuple(asked), spot
    return tuple(asked), None


def build_cases(seed=20261231):
    """Fixed pulls, then random maps."""
    rng = random.Random(seed)
    clear = ((1, 0, 0),) * 3
    cases = []
    for point in ((30, 10), (-30, -10), (4, 3), (0, 0), (1, 0), (0, -1), (-7, 25), (13, -13)):
        for reach in (0, 1, 7, 10, 40):
            cases.append((100, 100, 100 + point[0], 100 + point[1], reach, clear))
    for _ in range(300):
        caster_x, caster_y = rng.randrange(50, 500), rng.randrange(50, 500)
        tries = tuple((rng.choice((0, 1, 1, 2, 3)), rng.choice((0, 0, rng.randrange(-4, 5))), rng.choice((0, 0, rng.randrange(-4, 5))))
                      for _ in range(3))
        cases.append((caster_x, caster_y, caster_x + rng.randrange(-40, 41), caster_y + rng.randrange(-40, 41), rng.randrange(0, 30), tries))
    return cases


def text(case, answer):
    """A case and its answer as a line."""
    caster_x, caster_y, x, y, reach, tries = case
    asked, spot = answer
    flat = " ".join(f"{o} {dx} {dy}" for o, dx, dy in tries)
    landing = f"{spot[0]},{spot[1]}" if spot else "none"
    return f"{caster_x} {caster_y} {x} {y} {reach} {flat} | {' '.join(f'{a},{b}' for a, b in asked)} | {landing}"


def main():
    """Check, mutation-check or dump the cases."""
    m = Machine()
    cases = build_cases()
    got = [m.run(case) for case in cases]
    differ = sum(answer != model(case, None) for case, answer in zip(cases, got))
    if differ:
        print(f"{differ} of {len(cases)} cases differ", file=sys.stderr)
        return 1
    if "--dump" in sys.argv:
        print("// Made by tools/emu/leap_landing.py --dump (game.exe 1.14d). Do not edit.")
        for case, answer in zip(cases, got):
            print(f'"{text(case, answer)}",')
        return 0
    if "--mutation-check" in sys.argv:
        survivors = []
        for mutant in MUTANTS:
            caught = sum(answer != model(case, mutant) for case, answer in zip(cases, got))
            print(f"{'caught' if caught else 'SURVIVED'}: {mutant}: {caught} cases")
            survivors += [] if caught else [mutant]
        if survivors:
            return 1
    print(f"ok: {len(cases)} FUN_005d9a10 cases, 0 differ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
