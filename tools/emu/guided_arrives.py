# SPDX-License-Identifier: GPL-3.0-or-later
"""A guided missile's hit function (pSrvHitFunc 10, FUN_005aa650), with a unit struck or at the end of its frames.

    uv run python guided_arrives.py            # every case, `flags unit target town left found | answer flags frames turned`
    uv run python guided_arrives.py check      # the rule d2d ports (Fight::guide_arrives, skill_missile_hits), 0 differ

`flags` is the missile data's +0x28 (1 sent at a unit, 2 at a point, 5 one it found, 6 on past the point), `unit` 0 none
struck, 1 its target, 2 another; `target` whether it has one; `left` its frames left; `found` what the ring pick
(FUN_0056bd10) finds. The answer's bit 2 is `not a hit`: FUN_005adf10 returns 1 and the missile lives. FUN_005aa650,
FUN_005aa5b0 and FUN_005aa460 run for real on a fake Missiles.txt row (Param2 15, Range 128, LevRange 2, level 4).
"""
import itertools
import sys

import emu

ROW, FRAMES = 1, 128 + 3 * 2


class Rig:
    def __init__(self):
        e = self.e = emu.Emu()
        data, rows = e.alloc(0x1000), e.alloc(0x1A4 * 4)
        e.w32(0x744304, data)
        e.w32(data + 0xB64, rows)
        e.w32(data + 0xB6C, 4)
        row = rows + ROW * 0x1A4
        e.w32(row + 0x3C, 15)
        e.w32(row + 0x96, 128 | 2 << 16)
        self.game, self.owner, self.target, self.other, self.pick = (e.alloc(0x200) for _ in range(5))
        self.missile, self.path = e.alloc(0x200), e.alloc(0x200)
        e.w32(self.missile, 3)
        e.w32(self.missile + 4, ROW)
        e.w32(self.missile + 0x2C, self.path)
        self.case, self.log = {}, {}
        hooks = ((0x552FD0, lambda e: self.owner, 0), (0x5541B0, lambda e: 0, 0), (0x620BB0, lambda e: 0x1000, 1),
                 (0x61AB00, lambda e: self.case["town"], 1), (0x64A210, lambda e: 4, 1),
                 (0x648EB0, lambda e: 0, 1), (0x64A380, lambda e: self.case["left"], 1),
                 (0x553540, lambda e: self.target if self.case["target"] else 0, 2), (0x56BD10, self.ring, 6),
                 (0x648B90, lambda e: self.note(aim="unit"), 2), (0x648AD0, lambda e: self.note(aim="on"), 3),
                 (0x649970, lambda e: 1, 3), (0x6416D0, lambda e: 5, 2))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def note(self, **what):
        self.log.update(what)
        return 0

    def ring(self, e):
        assert (e.arg(2), e.arg(3), e.arg(4)) == (15, 3, 0xFFFFFFFF), "radius, flags, last id"
        return self.pick if self.case["found"] else 0

    def run(self, **case):
        e = self.e
        self.case, self.log = case, {}
        data = self.missile + 0x100
        e.mu.mem_write(data, bytes(0x40))
        e.w32(self.missile + 0x14, data)
        e.w32(data + 0x28, case["flags"])
        struck = (0, self.target, self.other)[case["unit"]]
        answer = e.call(0x5AA650, struck, ecx=self.game, edx=self.missile)
        frames = e.r32(data + 0x10) & 0xFFFF
        return answer, e.r32(data + 0x28), frames, self.log.get("aim", "-")


def cases():
    for flags, unit, left, found, town in itertools.product((1, 2, 5, 6), (0, 1, 2), (0, 1, 9), (0, 1), (0, 1)):
        target = int(flags in (1, 5))
        if unit != 1 or target:
            yield {"flags": flags, "unit": unit, "target": target, "town": town, "left": left, "found": found}


def rule(case):
    """What d2d does with it: (passes by or lives on, the flags after, its new frames, its new aim)."""
    flags, unit = case["flags"], case["unit"]
    if case["town"]:
        return False, flags, 0, "-"
    if flags == 2 and case["left"] < 1:                    # the point reached
        return True, 5 if case["found"] else 6, FRAMES, "unit" if case["found"] else "on"
    if flags == 2:
        return True, flags, 0, "-"
    return flags & 1 == 1 and unit == 2, flags, 0, "-"


def main():
    rig, differ, count = Rig(), 0, 0
    for case in cases():
        answer, flags, frames, aim = rig.run(**case)
        count += 1
        if sys.argv[1:] == ["check"]:
            if (answer & 4 != 0, flags, frames, aim) != rule(case):
                differ += 1
                print("differs", case, answer, flags, frames, aim, "d2d", rule(case))
        else:
            print(*(case[key] for key in ("flags", "unit", "target", "town", "left", "found")), "|", answer, flags, frames, aim)
    if sys.argv[1:] == ["check"]:
        print(f"{count} cases, {differ} differ")
        sys.exit(differ != 0)


if __name__ == "__main__":
    main()
