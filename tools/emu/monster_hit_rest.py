# SPDX-License-Identifier: GPL-3.0-or-later
"""The hit functions of a monster's missile that read its skill or target: test_monster_missile_skill_hits'.

    D2_MPQ_DIR=... D2_BUILD=... D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe \
        .venv/bin/python monster_hit_rest.py [--mutation-check]
    ... monster_hit_rest.py inc > ../../tests/monster_hit_rest_cases.inc   (what game.exe did, for the C++ test)

game.exe's tables loaded (skill_tips.boot); each function runs for real on a missile unit (type 3) of a real
Missiles.txt row, with the unit, path and stat callees hooked: they stand for those layers, not the claim.
Every case is held to a model written from the disassembly, and `--mutation-check` breaks the model one way
at a time and fails unless some case catches each.

- Hit 10, FUN_005aa650 (rows 86, 193, 329: guidedarrow, bonespirit, monbonespirit): in town 1; by the
  missile's data +0x28 (FUN_0064a730): bit 0 (at a unit, do 10) returns 4 (pass) for a struck unit that
  isn't its target (FUN_00553540), else 3; 0 returns 3.
- Hit 13, FUN_005aa8b0 (rows 96, 271, 336: the glacial spikes, hellmeteordown): returns 1 whatever it
  walks. One walk (FUN_0056bad0) at the missile's subtile over sHitPar1 (+0x4c), under 1 the skill's
  aurarangecalc (+0x64) and at least 1; sHitPar2 (+0x50), under 1 the auralencalc (+0x60, no floor), goes
  in the record's cold (+0x30) or freeze (+0x34) field by the row's EType when over 0 (FUN_005a8f20, run
  for real); HitFlags and ResultFlags OR-ed in. A skill outside the table: 1 and no walk.
- Hit 4, FUN_005b07a0 (rows 41, 87: explodingarrow, freezingarrow): returns 3. One FUN_0059fa30 per
  HitSubMissile1..4 over 0 (+0x24..): the owner, this missile, the class, its skill and level; FUN_005adf10
  runs the made one's hit at once only when the arrow's sHitPar1 is over 0 (it is 0 in both rows).
"""
import contextlib
import struct
import sys

import skill_tips
from unicorn.x86_const import UC_X86_REG_EDX

GLACIAL_SPIKE_ROWS, SPIRIT_ROWS, ARROW_ROWS = (96, 271, 336), (86, 193, 329), (41, 87)
SKILL = 0x40
RANGE_CALC, LENGTH_CALC = 0x1111, 0x2222
MUTATIONS = ("pass_target", "strike_others", "town_strikes", "blow_after_walk", "radius_not_clamped",
             "length_floored", "walk_without_skill", "flags_dropped", "arrow_ends_free", "sub_hit_always")


class Run:
    """One booted game.exe with every section's hooks."""

    def __init__(self):
        """Boot game.exe's tables and hook the unit, path and stat callees."""
        e = self.e = skill_tips.boot()
        tables = e.r32(0x744304)
        self.records = e.r32(tables + 0xB64)
        self.skill_record = e.r32(tables + 0xB98) + SKILL * 0x23C
        e.w32(self.skill_record + 0x64, RANGE_CALC)
        e.w32(self.skill_record + 0x60, LENGTH_CALC)
        self.game, self.owner, self.missile, self.target, self.other, self.path, self.made = (e.alloc(0x100) for _ in range(7))
        missile = e.view("unit", self.missile)
        missile.type, missile.path = 3, self.path
        state = self.state = {"owned": 1, "skill": SKILL, "range": 0, "length": 0, "walk": [], "made": [], "hit": [],
                              "town": 0, "data": 0, "aimed": 0}

        def walk(h):
            """FUN_0056bad0: x, y, radius, the record's flags, ResultFlags and cold / freeze lengths."""
            record = h.arg(3)
            state["walk"].append((h.arg(0), h.arg(1), h.arg(2), h.r32(record), h.r16(record + 4),
                                  h.r32(record + 0x30), h.r32(record + 0x34)))
            return 1

        def fill(h):
            """FUN_005a8c70: zero the record (its element roll is not the claim)."""
            h.mu.mem_write(h.arg(1), bytes(0x70))
            return 0

        def maker(h):
            """FUN_0059fa30: the creation block (EDX); the made unit."""
            block = h.mu.reg_read(UC_X86_REG_EDX)
            state["made"].append([h.r32(block + 4 * k) for k in range(0x17)])
            return self.made

        e.hook(0x552FD0, lambda h: self.owner if state["owned"] else 0, 0)
        e.hook(0x64A280, lambda h: state["skill"] & 0xFFFFFFFF, 1)
        e.hook(0x64A210, lambda h: 7, 1)
        e.hook(0x646CA0, lambda h: state["range" if h.arg(1) == RANGE_CALC else "length"] & 0xFFFFFFFF, 4)
        e.hook(0x6488C0, lambda h: 100, 1)
        e.hook(0x648900, lambda h: 200, 1)
        e.hook(0x5A8C70, fill, 2)
        e.hook(0x56BAD0, walk, 5)
        e.hook(0x59FA30, maker, 0)
        e.hook(0x5ADF10, lambda h: state["hit"].append((h.arg(0), h.arg(1))) or 0, 2)
        e.hook(0x620BB0, lambda h: 1, 1)
        e.hook(0x61AB00, lambda h: state["town"], 1)
        e.hook(0x64A730, lambda h: state["data"], 1)
        e.hook(0x648EB0, lambda h: 0, 1)
        e.hook(0x553540, lambda h: state["aimed"], 0)

    def on(self, row):
        """Point the missile at Missiles.txt `row` and forget what was recorded; its record's address."""
        self.e.view("unit", self.missile)["class"] = row
        for key in ("walk", "made", "hit"):
            self.state[key].clear()
        return self.records + row * 0x1A4

    @contextlib.contextmanager
    def pars(self, record, par1, par2):
        """The row's sHitPar1 / 2 as given, its own back after (a failed check too)."""
        own = self.e.read(record + 0x4C, 8)
        self.e.mu.mem_write(record + 0x4C, struct.pack("<ii", par1, par2))
        try:
            yield
        finally:
            self.e.mu.mem_write(record + 0x4C, own)


def check(found, want, what):
    """Raise unless game.exe's `found` is the model's `want` (not assert: python -O must not drop it)."""
    if found != want:
        raise AssertionError(f"{what}: game.exe {found}, model {want}")


def spirit(run, defect, kept=None):
    """Hit 10 over its rows; how many cases ran. `kept` takes game.exe's answers out of town."""
    count = 0
    for row in SPIRIT_ROWS:
        record = run.on(row)
        check(run.e.r16(record + 0xE), 10, f"row {row}'s hit function")
        for town in (0, 1):
            for data in (0, 1):
                for struck in (run.target, run.other):
                    run.state.update(town=town, data=data, aimed=run.target)
                    ret = run.e.call(0x5AA650, struck, ecx=run.game, edx=run.missile, limit=100000, require_return=True)
                    if kept is not None and not town:
                        kept.append((data, int(struck == run.target), ret))
                    want = 1 if town and defect != "town_strikes" else 3
                    if not (town and defect != "town_strikes") and data & 1:
                        if struck != run.target and defect != "strike_others":
                            want = 4
                        if struck == run.target and defect == "pass_target":
                            want = 4
                    check(ret, want, f"hit 10 row {row} town {town} data {data} target {struck == run.target}")
                    count += 1
    return count


def spikes(run, defect, kept=None):
    """Hit 13 over its rows, sHitPar1 / 2 and both calcs varied; how many cases ran. `kept` takes the walks."""
    e, state, count = run.e, run.state, 0
    for row in GLACIAL_SPIKE_ROWS:
        record = run.on(row)
        check(e.r16(record + 0xE), 13, f"row {row}'s hit function")
        own = e.r32(record + 0x4C), e.r32(record + 0x50)
        hit_flags, result_flags = e.r32(record + 0xA8), e.r16(record + 0xAC)
        for par1 in sorted({own[0], 0, 3}):
            for par2 in sorted({own[1], 0, 9}):
                for radius in (-2, 0, 4):
                    for length in (-1, 0, 75):
                        for skill_ok in (1, 0):
                            run.on(row)
                            state.update(owned=1, skill=SKILL if skill_ok else -1, range=radius, length=length)
                            with run.pars(record, par1, par2):
                                ret = e.call(0x5AA8B0, run.target, ecx=run.game, edx=run.missile, limit=100000, require_return=True)
                            walked = [w[:5] + (w[5] or w[6],) for w in state["walk"]]
                            if kept is not None:
                                at, frames = (walked[0][2], walked[0][5]) if walked else (-1, 0)
                                kept.append((int(row != 336), par1, par2, radius, length, skill_ok, at, frames))
                            over = par1 if par1 > 0 else radius if defect == "radius_not_clamped" else max(radius, 1)
                            frames = par2 if par2 > 0 else max(length, 1) if defect == "length_floored" else length
                            flags = (0, 0) if defect == "flags_dropped" else (hit_flags, result_flags)
                            walks = skill_ok or defect == "walk_without_skill"
                            # hellmeteordown's EType is fire: FUN_005a8f20 puts no length in its record
                            cold = frames if frames > 0 and row != 336 else 0
                            want = [(100, 200, over & 0xFFFFFFFF, *flags, cold)] if walks else []
                            check((ret, walked), (3 if defect == "blow_after_walk" and skill_ok else 1, want),
                                  f"hit 13 row {row} par {par1}/{par2} calcs {radius}/{length} skill {skill_ok}")
                            count += 1
    return count


def arrows(run, defect, kept=None):
    """Hit 4 over its rows, its own sHitPar1 varied; how many cases ran. `kept` takes the rows' own."""
    e, state, count = run.e, run.state, 0
    for row in ARROW_ROWS:
        record = run.on(row)
        check(e.r16(record + 0xE), 4, f"row {row}'s hit function")
        subs = [s for s in struct.unpack("<4h", e.mu.mem_read(record + 0x24, 8)) if s > 0]
        own = e.r32(record + 0x4C)
        for par1 in (own, 0, 3):
            run.on(row)
            state.update(owned=1, skill=SKILL)
            with run.pars(record, par1, e.r32(record + 0x50)):
                ret = e.call(0x5B07A0, run.target, ecx=run.game, edx=run.missile, limit=100000, require_return=True)
            if kept is not None and par1 == own:
                kept.append((len(state["made"]), state["made"][0][11], state["made"][0][12], len(state["hit"]), ret))
            made = [(block[0], block[1], block[2], block[4], block[11], block[12]) for block in state["made"]]
            check(made, [(0, run.owner, run.missile, sub, SKILL, 7) for sub in subs], f"hit 4 row {row}'s subs")
            check(ret, 2 if defect == "arrow_ends_free" else 3, f"hit 4 row {row}'s return")
            at_once = par1 > 0 or defect == "sub_hit_always"
            check(state["hit"], [(run.target, 1)] * len(subs) if at_once else [], f"hit 4 row {row} par {par1}")
            count += 1
    return count


def inc(run):
    """Print game.exe's answers, once each, as the arrays the C++ test includes (each checked on the way)."""
    print("// Stock game.exe 1.14d, FUN_005aa650, FUN_005aa8b0, FUN_005b07a0; generated by tools/emu/monster_hit_rest.py inc.")
    for section, what in ((spirit, "constexpr GuidedCase kGuided[] = {   // guided, its target, returned"),
                          (spikes, "constexpr SpikeCase kSpikes[] = {     // cold, sHitPar1, sHitPar2, range calc, length calc, "
                                   "has a skill, radius walked (-1: no walk), frames"),
                          (arrows, "constexpr ArrowCase kArrows[] = {     // subs made, their skill and level, hits run at once, returned")):
        kept = []
        section(run, None, kept)
        print(what)
        for case in dict.fromkeys(kept):
            print("    { " + ", ".join(map(str, case)) + " },")
        print("};")


def main():
    """Run every section, then with --mutation-check each mutation over them all."""
    if sys.argv[1:] not in ([], ["--mutation-check"], ["inc"]):
        sys.exit("usage: monster_hit_rest.py [--mutation-check | inc]")
    run = Run()
    if sys.argv[1:] == ["inc"]:
        inc(run)
        return
    for name, section in (("hit 10", spirit), ("hit 13", spikes), ("hit 4", arrows)):
        print(f"{name}: {section(run, None)} cases ok")
    if not sys.argv[1:]:
        return
    missed = []
    for defect in MUTATIONS:
        try:
            spirit(run, defect), spikes(run, defect), arrows(run, defect)
            missed.append(defect)
        except AssertionError as caught:
            print(f"caught {defect}: {caught}")
    sys.exit(f"not caught: {missed}" if missed else 0)


if __name__ == "__main__":
    main()
