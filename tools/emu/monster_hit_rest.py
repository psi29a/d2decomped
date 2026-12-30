# SPDX-License-Identifier: GPL-3.0-or-later
"""The hit functions of a monster's missile that read its target or skill: test_monster_missile_skill_hits'.

    D2_MPQ_DIR=... D2_BUILD=... D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe \
        .venv/bin/python monster_hit_rest.py [--mutation-check]

game.exe's tables loaded (skill_tips.boot); each function runs for real on a missile unit (type 3) of a real
Missiles.txt row, with the unit, path and stat callees hooked: they stand for those layers, not the claim.
Every case is held to a model written from the disassembly, and `--mutation-check` breaks the model one way
at a time and fails unless some case catches each.

- Hit 10, FUN_005aa650 (rows 86, 193, 329: guidedarrow, bonespirit, monbonespirit): in town 1; by the
  missile's data +0x28 (FUN_0064a730): bit 0 (at a unit, do 10) returns 4 (pass) for a struck unit that
  isn't its target (FUN_00553540), else 3; 0 returns 3.
"""
import sys

import skill_tips

SPIRIT_ROWS = (86, 193, 329)
MUTATIONS = ("pass_target", "strike_others", "town_strikes")


class Run:
    """One booted game.exe with the hooks."""

    def __init__(self):
        """Boot game.exe's tables and hook the unit and path callees."""
        e = self.e = skill_tips.boot()
        self.records = e.r32(e.r32(0x744304) + 0xB64)
        self.game, self.missile, self.target, self.other, self.path = (e.alloc(0x100) for _ in range(5))
        e.w32(self.missile, 3)
        e.w32(self.missile + 0x2C, self.path)
        state = self.state = {"town": 0, "data": 0, "aimed": 0}
        e.hook(0x620BB0, lambda h: 1, 1)
        e.hook(0x61AB00, lambda h: state["town"], 1)
        e.hook(0x64A730, lambda h: state["data"], 1)
        e.hook(0x648EB0, lambda h: 0, 1)
        e.hook(0x553540, lambda h: state["aimed"], 0)

    def on(self, row):
        """Point the missile at Missiles.txt `row`; its record's address."""
        self.e.w32(self.missile + 4, row)
        return self.records + row * 0x1A4


def check(found, want, what):
    """Raise unless game.exe's `found` is the model's `want` (not assert: python -O must not drop it)."""
    if found != want:
        raise AssertionError(f"{what}: game.exe {found}, model {want}")


def spirit(run, defect):
    """Hit 10 over its rows; how many cases ran."""
    count = 0
    for row in SPIRIT_ROWS:
        record = run.on(row)
        check(run.e.r16(record + 0xE), 10, f"row {row}'s hit function")
        for town in (0, 1):
            for data in (0, 1):
                for struck in (run.target, run.other):
                    run.state.update(town=town, data=data, aimed=run.target)
                    ret = run.e.call(0x5AA650, struck, ecx=run.game, edx=run.missile, limit=100000, require_return=True)
                    want = 1 if town and defect != "town_strikes" else 3
                    if not (town and defect != "town_strikes") and data & 1:
                        if struck != run.target and defect != "strike_others":
                            want = 4
                        if struck == run.target and defect == "pass_target":
                            want = 4
                    check(ret, want, f"hit 10 row {row} town {town} data {data} target {struck == run.target}")
                    count += 1
    return count


def main():
    """Run every section, or each mutation over them all."""
    if sys.argv[1:] not in ([], ["--mutation-check"]):
        sys.exit("usage: monster_hit_rest.py [--mutation-check]")
    run = Run()
    if not sys.argv[1:]:
        for name, section in (("hit 10", spirit),):
            print(f"{name}: {section(run, None)} cases ok")
        return
    missed = []
    for defect in MUTATIONS:
        try:
            spirit(run, defect)
            missed.append(defect)
        except AssertionError as caught:
            print(f"caught {defect}: {caught}")
    sys.exit(f"not caught: {missed}" if missed else 0)


if __name__ == "__main__":
    main()
