# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 005e0390 005e0400
"""When a Bone Wall ends: MonAI row 84's init (FUN_005e0390) and think (FUN_005e0400), game.exe's answers for d2d's.

    uv run python bone_wall_end.py                                  # run the cases, compare with the committed file
    uv run python bone_wall_end.py inc > ../../tests/bone_wall_end_cases.inc
    uv run python bone_wall_end.py --mutation-check

Real: both functions, over a Skills table of one planted row (Skill1's +0x14c, the word the init adds to the frame).
The think runs 25 frames after the piece is made (the cadence's first step, not these functions'), then as long after
as it asks to stand, until it asks for mode 0. Hooked: FUN_005de080 (stand) and FUN_005ddfc0 (a mode at a spot).

A case line: `frames | end`: the planted word, and how many frames after the piece is made it goes into DT.
d2d replays it in tests/game/test_bone_wall_end.cpp (Fight::summon's pet.until).
"""
import os
import sys

import emu

INIT, THINK, STAND, MODE_AT = 0x5E0390, 0x5E0400, 0x5DE080, 0x5DDFC0
DATA_TABLES, SKILLS_AT, SKILLS_COUNT, SKILL_ROW, LAST = 0x744304, 0xB98, 0xBA0, 0x23C, 0x14C
MADE, FIRST_THINK = 1000, 25
# Both sides of the first think and of the 15-frame steps after it, and 1.14d's own 600.
FRAMES = (0, 1, 24, 25, 26, 39, 40, 41, 54, 55, 56, 100, 599, 600, 610, 611, 1000)
# Byte patches the cases must notice: the think's `>=` as `>` (jge -> jg) and its 15-frame stand.
MUTANTS = {"ends_on_the_frame": (0x5E0411, b"\x7f"), "stands_14": (0x5E0423, b"\x0e")}
USAGE = "usage: bone_wall_end.py [inc | --mutation-check]"
CASES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../tests/bone_wall_end_cases.inc")


class Rig:
    """One emulator with the game, a unit, its AI control, params block and a one-row Skills table."""
    def __init__(self, mutant=None):
        """A fresh Emu with a one-row Skills table, patched by a mutant."""
        e = self.e = emu.Emu()
        if mutant:
            at, patch = MUTANTS[mutant]
            e.mu.mem_write(at, patch)
        self.game, self.unit, self.params, self.control, self.stats = (e.alloc(0x200) for _ in range(5))
        tables, self.rows = e.alloc(0xC00), e.alloc(2 * SKILL_ROW)
        e.w32(tables + SKILLS_AT, self.rows)
        e.w32(tables + SKILLS_COUNT, 2)
        e.w32(DATA_TABLES, tables)
        e.mu.mem_write(self.stats + 0x170, (1).to_bytes(2, "little"))
        e.w32(self.params, self.control)
        e.w32(self.params + 0x1C, self.stats)
        self.stood, self.ended = None, False
        e.hook(STAND, self.stand, 1)
        e.hook(MODE_AT, self.end, 3)

    def stand(self, e):
        """FUN_005de080: the frames the think asks to wait."""
        self.stood = e.arg(0)
        return 0

    def end(self, e):
        """FUN_005ddfc0: the piece goes into mode 0."""
        if e.arg(0) != 0:
            raise RuntimeError(f"mode {e.arg(0)}")
        self.ended = True
        return 0

    def run(self, frames):
        """Frames after it's made that the piece goes into DT."""
        e = self.e
        e.w32(self.rows + SKILL_ROW + LAST, frames)
        e.w32(self.game + 0xA8, MADE)
        e.call(INIT, self.params, ecx=self.game, limit=10_000)
        frame, self.ended = MADE + FIRST_THINK, False
        for _ in range(1000):
            e.w32(self.game + 0xA8, frame)
            self.stood = None
            e.call(THINK, self.params, ecx=self.game, edx=self.unit, limit=10_000)
            if self.ended:
                return frame - MADE
            if not self.stood:
                raise RuntimeError(f"{frames}: neither stood nor ended at {frame}")
            frame += self.stood
        raise RuntimeError(f"{frames}: never ended")


def differences(rows, mutant=None):
    """How many cases game.exe (patched by a mutant) no longer gives."""
    rig = Rig(mutant)
    return sum(rig.run(frames) != end for frames, end in rows)


def main(args):
    """inc writes the case file; else compare with it, and with --mutation-check the mutants."""
    if args == ["inc"]:
        rig = Rig()
        print("// tools/emu/bone_wall_end.py inc: game.exe's FUN_005e0390 and FUN_005e0400, a case a line: frames, end.")
        for frames in FRAMES:
            print(f"{{ {frames}, {rig.run(frames)} }},")
        return 0
    if args not in ([], ["--mutation-check"]):
        sys.exit(USAGE)
    with open(CASES, encoding="utf-8") as cases:
        rows = [tuple(int(value) for value in row.strip(" {},\n").split(",")) for row in cases if row.startswith("{")]
    bad = differences(rows)
    if bad or not rows:
        print(f"FAIL: {bad} of {len(rows)} cases differ from game.exe")
        return 1
    print(f"ok: {len(rows)} Bone Wall ends")
    if args:
        for mutant in MUTANTS:
            caught = differences(rows, mutant)
            if not caught:
                print(f"FAIL: mutant {mutant} was not caught")
                return 1
            print(f"caught: {mutant}: {caught} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
