# SPDX-License-Identifier: GPL-3.0-or-later
"""A level's size and place from its def, in stock game.exe 1.14d.

Run: cd tools/emu && uv run python level_size.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: 00642d10

FUN_00642d10 (ECX the act, EDX a level) runs for real on random defs. Hooked: FUN_0061e470 (the level def of an id) and
FUN_00642ae0 (an act's level made when it isn't in its list). The claim, d2d's drlg::level_size and level_origin:
  - the size is the def's width +0xc and height +0x18 (three of each: Levels.txt SizeX / SizeY, then (N), (H)) at the
    act's difficulty byte (+0x450), into the level's +0x24 / +0x28;
  - the place is the def's offset (+0x24 / +0x28), from the Depend level's (+0x2c, its id) own place when it has one,
    into +0x1c / +0x20.
--mutation-check plants defects in the model.
"""
import argparse
import random
import sys

import emu

FUNC, DEF, MAKE = 0x642D10, 0x61E470, 0x642AE0
MUTATIONS = ("normal_only", "swapped", "no_depend", "always_made")


def model(case, mutation=None):
    """The level's x, y, width and height, and whether the Depend level was made."""
    at = 0 if mutation == "normal_only" else case["difficulty"]
    size = case["widths"][at], case["heights"][at]
    if mutation == "swapped":
        size = size[::-1]
    x, y = case["offset"]
    made = bool(case["depend"]) and (case["depend"] not in [level for level, _place in case["levels"]] or mutation == "always_made")
    if case["depend"] and mutation != "no_depend":
        from_x, from_y = case["made"] if made else dict(case["levels"])[case["depend"]]
        x, y = x + from_x, y + from_y
    return (x, y, *size), made


def build(rng):
    """One case: a def, the act's difficulty and its levels."""
    near = lambda: rng.randrange(-4000, 4000)
    return {"difficulty": rng.randrange(3), "widths": [rng.randrange(1, 400) for _ in range(3)], "heights": [rng.randrange(1, 400) for _ in range(3)],
            "offset": (near(), near()), "depend": rng.choice((0, 0, 5, 6, 7)), "levels": [(level, (near(), near())) for level in (5, 6)], "made": (near(), near())}


class Rig:
    """The function over a made-up act, level list and def."""

    def __init__(self, exe):
        e = self.e = emu.Emu(exe)
        self.act, self.level, self.other, self.row = e.alloc(0x500), e.alloc(0x200), e.alloc(0x200), e.alloc(0x100)
        self.listed = [e.alloc(0x200) for _ in range(2)]
        self.made = False
        e.hook(DEF, lambda m: self.row, 0)
        e.hook(MAKE, self.make, 0)

    def make(self, _m):
        self.made = True
        return self.other

    def place(self, level, number, place, following):
        view = self.e.view("drlg_level", level)
        view.x, view.y = place
        view.id, view.next = number, following

    def run(self, case):
        """game.exe's answer for one case."""
        e, self.made = self.e, False
        row, act, level = e.view("level_def", self.row), e.view("drlg_act", self.act), e.view("drlg_level", self.level)
        row.width, row.width_n, row.width_h = case["widths"]
        row.height, row.height_n, row.height_h = case["heights"]
        row.offset_x, row.offset_y = case["offset"]
        row.depend = case["depend"]
        act.difficulty, act.levels = case["difficulty"], self.listed[0]
        for index, (number, place) in enumerate(case["levels"]):
            self.place(self.listed[index], number, place, self.listed[index + 1] if index + 1 < len(self.listed) else 0)
        self.place(self.other, case["depend"], case["made"], 0)
        level.id = 9
        e.call(FUNC, ecx=self.act, edx=self.level, require_return=True)
        return (level.x, level.y, level.w, level.h), self.made


def compare(rig, count, mutation=None):
    """How many cases differ between game.exe and the model."""
    rng, bad = random.Random(642), 0
    for _ in range(count):
        case = build(rng)
        got, want = rig.run(case), model(case, mutation)
        if got != want:
            bad += 1
            if mutation is None and bad <= 3:
                print(f"{case}\n  game {got}\n  model {want}")
    return bad


def main():
    """Compare, and with --mutation-check prove each mutant of the model is caught."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe")
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig(args.exe)
    if bad := compare(rig, args.count):
        sys.exit(f"FAIL: {bad} of {args.count} differ")
    print(f"ok: {args.count} levels through FUN_00642d10")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, 500, name)
            print(f"mutant {name}: {'caught' if caught else 'NOT CAUGHT'} ({caught})")
            if not caught:
                sys.exit(1)


if __name__ == "__main__":
    main()
