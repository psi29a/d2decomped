# SPDX-License-Identifier: GPL-3.0-or-later
"""More server hit functions a monster's missile runs: the oracle for test_monster_hit_slots.

    D2_MPQ_DIR=... D2_BUILD=... D2_PATCH_INSTALLER=... \
        .venv/bin/python monster_hit_slots.py [--mutation-check] > ../../tests/monster_hit_slots_cases.inc

game.exe's tables loaded (skill_tips.boot); each function runs for real on a missile unit (type 3)
whose class is a real Missiles.txt row (its sHitPar and sub-missile columns varied), with the callees
named below hooked: they stand for the unit and stat layer, not the claim. Each section holds a model
written from the disassembly; every case is checked against it, and `--mutation-check` breaks the
model one way at a time and fails unless some case catches each.

- Hit 2, FUN_005a9d80 -> FUN_005a9370 (the catapult's plague ball, rows 419 and 436, and the row's
  sHitPar1..3 varied): the owner (FUN_00552fd0, EDX of FUN_005a9370), then FUN_0059fa30's block per
  spoke: flags [0] 0x17, or 0x1f with a loop count [0xd] when sHitPar3 is over 0, the class [4], the start
  [5] / [6] (the unit FUN_0045adf0 / FUN_0045ae20 read: the struck unit when given, else the missile),
  the way [7] / [8] (0x6e2510 / 0x6e24d0 entries from 0 in steps of sHitPar2, at least 1; then from 1 in
  steps of sHitPar1 when it is not 0) and the velocity [10] (the sub's Param1 / Param2 << 7). Returns 3.
- Hit 12, FUN_005aa730 (chain lightning, rows 93, 232 and 267): returns 3 (the unit's damage, and it
  ends) whatever its CollideKill, with a unit or none, an owner or none; a next unit is looked for only
  with an owner, a unit struck and the missile's data +0x28 (FUN_0064a730) over 1: the ring pick
  FUN_0056bd10 (radius sHitPar1, else the skill's calc, at least 1; filter 0x88583; the struck unit's
  id left out) and, when it finds another unit, one FUN_0059fa30 of the same class with +0x28 less 1.
  Only a bad row returns 1.
- Hit 50, FUN_005ac800 (plague vines trail, row 475): with a unit struck it returns 2 (damage, flies on)
  while the missile's frames flown (FUN_0064a3b0) are under its total (FUN_0064a300) less sHitPar1
  (+0x4c), else 0 (the unit passed by); with no unit 0; a missile whose class has no row 1.
- Hit 56, FUN_005acc50 (diablogeddoncontrol, rows 577 and 670): with an owner (FUN_00552fd0), the
  record FUN_005a89a0 builds for the missile with no target (its stack 0) has the row's HitFlags (+0xa8)
  and ResultFlags (+0xac) OR-ed in and is walked (FUN_0056bad0) over sHitPar1 (+0x4c) subtiles of
  the missile's own subtile; sHitPar1 under 1 takes the skill's aurarangecalc (skill +0x64,
  FUN_00646ca0), at least 1, and a skill outside the table ends it with no walk and no sub. Then
  HitSubMissile1 (+0x24) when 0 or more: FUN_0056ede0 (skill, level, class, x, y). Returns 1.
"""
import struct
import sys

import skill_tips
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

START = {"missile": (100, 200), "target": (300, 400)}

SKILL = 0x40


def signed(value, bits=32):
    """The two's-complement reading of an unsigned `bits`-wide value."""
    return value - (1 << bits) if value >> (bits - 1) else value


class Run:
    """One booted game.exe with the hooks every section shares."""

    def __init__(self):
        """Boot game.exe's tables and hook the callees every section shares (the unit and stat layer)."""
        e = self.e = skill_tips.boot()
        tables = e.r32(0x744304)
        self.records, self.count = e.r32(tables + 0xB64), e.r32(tables + 0xB6C)
        self.skills = e.r32(tables + 0xB98)
        self.skillrec = e.alloc(0x100)
        e.w32(self.skillrec + 0x64, 0x77)
        self.game, self.owner, self.missile, self.target, self.path = (e.alloc(0x100) for _ in range(5))
        e.w32(self.missile, 3)
        e.w32(self.missile + 0x2C, self.path)
        self.state = {"owned": 1, "skill": SKILL, "calc": 0, "calc_args": [], "walk": [], "roll": [], "sub": [], "age": 0, "total": 0, "spokes": [], "data": 0, "pick": [], "found": 0, "set_data": []}
        state = self.state

        def owner(h):
            """FUN_00552fd0: the missile's owner, or none."""
            return self.owner if state["owned"] else 0

        def calc(h):
            """FUN_00646ca0: the skill calc, asserted to be the owner's."""
            state["calc_args"].append((h.arg(0), h.arg(1)))
            assert h.arg(0) == self.owner
            return state["calc"] & 0xFFFFFFFF

        def roll(h):            # FUN_005a89a0: ECX the game, EDX the owner; the missile, the target, the record
            """FUN_005a89a0: zero the record and note the target it was given."""
            h.mu.mem_write(h.arg(2), bytes(0x70))
            assert h.arg(0) == self.missile and h.mu.reg_read(UC_X86_REG_EDX) == self.owner
            state["roll"].append(h.arg(1))
            return 0

        def walk(h):            # x, y, radius, record, 0
            """FUN_0056bad0: record x, y, radius and the record's first dword and word."""
            record = h.arg(3)
            state["walk"].append((h.arg(0), h.arg(1), h.arg(2), h.r32(record), h.r16(record + 4), h.arg(4)))
            return 1

        def sub(h):             # EDX the owner; skill, level, class, x, y
            """FUN_0056ede0: record the sub-missile asked for."""
            state["sub"].append((h.mu.reg_read(UC_X86_REG_EDX), h.arg(0), h.arg(1), h.arg(2), h.arg(3), h.arg(4)))
            return 1

        e.hook(0x552FD0, owner, 0)
        e.hook(0x64A280, lambda h: state["skill"] & 0xFFFFFFFF, 1)
        e.hook(0x64A210, lambda h: 1, 1)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x6488C0, lambda h: 100, 1)
        e.hook(0x648900, lambda h: 200, 1)
        e.hook(0x5A89A0, roll, 3)
        e.hook(0x56BAD0, walk, 5)
        e.hook(0x56EDE0, sub, 5)

        def at_x(h):             # FUN_0045adf0 / FUN_0045ae20: the unit in ECX
            """FUN_0045adf0: the unit's subtile x."""
            return START["target" if h.mu.reg_read(UC_X86_REG_ECX) == self.target else "missile"][0]

        def at_y(h):
            """FUN_0045ae20: the unit's subtile y."""
            return START["target" if h.mu.reg_read(UC_X86_REG_ECX) == self.target else "missile"][1]

        def maker(h):            # FUN_0059fa30: EDX the block
            """FUN_0059fa30: record the creation block."""
            block = h.mu.reg_read(UC_X86_REG_EDX)
            state["spokes"].append([h.r32(block + 4 * k) for k in range(0x17)])
            return 1

        def pick(h):             # FUN_0056bd10: x, y, radius, filter, the struck unit's id, 0
            """FUN_0056bd10: record the ring pick asked for."""
            state["pick"].append((h.arg(0), h.arg(1), h.arg(2), h.arg(3), h.arg(4), h.arg(5)))
            return state["found"]

        e.hook(0x64A730, lambda h: state["data"] & 0xFFFFFFFF, 1)
        e.hook(0x64A710, lambda h: state["set_data"].append(h.arg(0)) or 0, 1)
        e.hook(0x45C4B0, lambda h: self.skillrec, 0)
        e.hook(0x56BD10, pick, 6)
        e.hook(0x45ADF0, at_x, 0)
        e.hook(0x45AE20, at_y, 0)
        e.hook(0x59FA30, maker, 0)
        e.hook(0x64A3B0, lambda h: state["age"] & 0xFFFFFFFF, 1)
        e.hook(0x64A300, lambda h: state["total"] & 0xFFFFFFFF, 1)

    def unit_id(self):
        """The struck unit's id (+0xc)."""
        return self.e.r32(self.target + 0xC)

    def row(self, index):
        """Missiles.txt record `index`'s address."""
        return self.records + index * 0x1A4

    def reset(self):
        """Forget what the hooks recorded."""
        for key in ("calc_args", "walk", "roll", "sub"):
            self.state[key].clear()


# ---- hit 56 -----------------------------------------------------------------------------------

ARMAGEDDON_ROWS = (577, 670)
CALL_56 = ("none", "no_owner", "no_skill_walk", "radius_not_clamped", "sub_without_owner",
           "flags_dropped", "roll_with_target", "sub_always")


def model_56(row, par1, sub, skill_ok, calc, owned, hit_flags, result_flags, defect="none"):
    """What FUN_005acc50 asks of its neighbours: (walked, radius, flags, rolled with target, sub class or -1)."""
    if not owned and defect != "no_owner":
        return (0, 0, 0, 0, sub if defect == "sub_without_owner" else -1)
    radius = par1
    if par1 < 1:
        if not skill_ok and defect != "no_skill_walk":
            return (0, 0, 0, 0, -1)
        radius = calc if defect == "radius_not_clamped" else max(calc, 1)
    flags = (0, 0) if defect == "flags_dropped" else (hit_flags, result_flags)
    made = sub if sub >= 0 else (0 if defect == "sub_always" else -1)
    return (1, radius, flags, 1 if defect == "roll_with_target" else 0, made)


def run_56(run, mutate):
    """Run FUN_005acc50 over rows 577 and 670 and check the model; with `mutate`, every mutation must be caught."""
    e, state = run.e, run.state
    cases = []
    for row in ARMAGEDDON_ROWS:
        record = run.row(row)
        assert e.r16(record + 0xE) == 56
        e.w32(run.missile + 4, row)
        own_par1, own_sub = e.r32(record + 0x4C), signed(e.r16(record + 0x24), 16)
        hit_flags, result_flags = e.r32(record + 0xA8), e.r16(record + 0xAC)
        for par1 in sorted({signed(own_par1), -1, 0, 1, 7}):
            for sub in sorted({own_sub, -1}):
                for skill_ok in (1, 0):
                    for calc in (-3, 0, 1, 4):
                        if par1 > 0 and (not skill_ok or calc != 0):
                            continue                  # the calc is read only when sHitPar1 is under 1
                        for owned in (1, 0):
                            e.w32(record + 0x4C, par1 & 0xFFFFFFFF)
                            e.mu.mem_write(record + 0x24, struct.pack("<h", sub))
                            state.update(owned=owned, skill=SKILL if skill_ok else -1, calc=calc)
                            run.reset()
                            ret = e.call(0x5ACC50, ecx=run.game, edx=run.missile)
                            assert ret == 1, f"hit 56 returned {ret}"
                            walked = state["walk"]
                            made = state["sub"]
                            got = (len(walked), walked[0][2] if walked else 0,
                                   (walked[0][3], walked[0][4]) if walked else 0,
                                   1 if state["roll"] and state["roll"][0] != 0 else 0, made[0][3] if made else -1)
                            if walked:
                                assert walked[0][:2] == (100, 200) and walked[0][5] == 0, walked[0]
                            if made:
                                assert made[0][0] == run.owner and made[0][2] == 1
                                assert (made[0][4], made[0][5]) == (100, 200)
                            cases.append((row, par1, sub, skill_ok, calc, owned, hit_flags, result_flags, got))
        e.w32(record + 0x4C, own_par1)
        e.mu.mem_write(record + 0x24, struct.pack("<h", own_sub))
    for case in cases:
        row, par1, sub, skill_ok, calc, owned, hit_flags, result_flags, got = case
        want = model_56(row, par1, sub, skill_ok, calc, owned, hit_flags, result_flags)
        assert got == want, f"hit 56 {case}: game.exe {got}, model {want}"
    if mutate:
        for defect in CALL_56[1:]:
            caught = any(model_56(*case[:8], defect=defect) != case[8] for case in cases)
            assert caught, f"hit 56 mutation not caught: {defect}"
    return cases


# ---- hit 12 -----------------------------------------------------------------------------------

MUTATIONS_12 = ("none", "no_unit_returns_one", "no_owner_returns_one", "data_one_chains", "radius_unclamped")


def model_12(par1, calc, data, owned, target, found, defect="none"):
    """FUN_005aa730: (return, ring picks made, radius asked, missiles made)."""
    ret = 3
    if defect == "no_unit_returns_one" and not target or defect == "no_owner_returns_one" and not owned:
        ret = 1
    if not owned or not target or data <= (0 if defect == "data_one_chains" else 1):
        return (ret, 0, 0, 0)
    radius = par1 if par1 > 0 else (calc if defect == "radius_unclamped" else max(calc, 1))
    return (ret, 1, radius, 1 if found else 0)


def run_12(run, mutate):
    """Run FUN_005aa730 over rows 93, 232 and 267 and check the model (and its mutations)."""
    e, state = run.e, run.state
    cases = []
    for row in (93, 232, 267):
        record = run.row(row)
        assert e.r16(record + 0xE) == 12
        e.w32(run.missile + 4, row)
        own = e.r32(record + 0x4C)
        for par1 in sorted({signed(own), 0, 4}):
            e.w32(record + 0x4C, par1 & 0xFFFFFFFF)
            for calc in (-2, 3):
                for data in (0, 1, 2, 5):
                    for owned in (1, 0):
                        for target in (1, 0):
                            for found in (0, 1):
                                state.update(owned=owned, data=data, calc=calc, found=run.target + 0x40 if found else 0)
                                state["pick"].clear(); state["spokes"].clear(); state["set_data"].clear()
                                ret = e.call(0x5AA730, run.target if target else 0, ecx=run.game, edx=run.missile)
                                made = len(state["spokes"])
                                if made:
                                    assert state["spokes"][0][0] == 0x21 and state["spokes"][0][4] == row
                                    assert state["set_data"] and state["pick"][0][4] == run.unit_id()
                                got = (ret, len(state["pick"]), state["pick"][0][2] if state["pick"] else 0, made)
                                if state["pick"]:
                                    assert state["pick"][0][3] == 0x88583 and state["pick"][0][5] == 0
                                cases.append((row, par1, calc, data, owned, target, found, got))
        e.w32(record + 0x4C, own)
    for case in cases:
        want = model_12(*case[1:7])
        assert case[7] == want, f"hit 12 {case[:7]}: game.exe {case[7]}, model {want}"
    if mutate:
        for defect in MUTATIONS_12[1:]:
            assert any(model_12(*case[1:7], defect=defect) != case[7] for case in cases), f"hit 12 mutation not caught: {defect}"
    state["data"] = 0
    return cases


# ---- hit 2 ------------------------------------------------------------------------------------

MUTATIONS_2 = ("none", "even_step_two", "odd_stride_one", "odd_without_par1", "start_missile", "loops_dropped", "no_owner_gate",
               "flags_fixed")


def model_2(ways, par1, par2, par3, sub1, sub2, target, owned, defect="none"):
    """FUN_005a9d80 -> FUN_005a9370: the spokes made, each (flags, start, way, velocity, loops)."""
    if not owned and defect != "no_owner_gate":
        return []
    flags = 0x17 if defect == "flags_fixed" or par3 <= 0 else 0x1f
    loops = 0 if defect == "loops_dropped" or par3 <= 0 else par3
    start = START["missile" if defect == "start_missile" or not target else "target"]
    made = []
    for index in range(0, 16, 2 if defect == "even_step_two" else max(par2, 1)):
        made.append((flags, start, ways[index], sub1 << 7, loops))
    if par1 != 0 or defect == "odd_without_par1":
        for index in range(1, 16, 1 if defect == "odd_stride_one" else max(par1, 1)):
            made.append((flags, start, ways[index], sub2 << 7, loops))
    return made


def run_2(run, mutate):
    """Run FUN_005a9d80 over rows 419 and 436 and check the model (and its mutations)."""
    e, state = run.e, run.state
    ways = [(signed(e.r32(0x6E2510 + 4 * k)), signed(e.r32(0x6E24D0 + 4 * k))) for k in range(16)]
    cases = []
    for row in (419, 436):
        record = run.row(row)
        assert e.r16(record + 0xE) == 2
        e.w32(run.missile + 4, row)
        sub_class = signed(e.r16(record + 0x24), 16)
        sub1, sub2 = e.r32(run.row(sub_class) + 0x38), e.r32(run.row(sub_class) + 0x3C)
        own = [e.r32(record + 0x4C + 4 * k) for k in range(3)]
        for par1, par2, par3 in sorted({tuple(signed(v) for v in own), (0, 1, 0), (1, 0, 3), (3, 2, 0), (2, 3, 5)}):
            for target in (0, 1):
                for owned in (1, 0):
                    for k, value in enumerate((par1, par2, par3)):
                        e.w32(record + 0x4C + 4 * k, value & 0xFFFFFFFF)
                    state.update(owned=owned)
                    state["spokes"].clear()
                    ret = e.call(0x5A9D80, run.target if target else 0, ecx=run.game, edx=run.missile)
                    assert ret == 3
                    got = []
                    for block in state["spokes"]:
                        assert block[1] == run.owner and block[4] == sub_class
                        got.append((block[0], (block[5], block[6]), (signed(block[7]), signed(block[8])), block[10], block[0xD]))
                    cases.append((row, par1, par2, par3, sub1, sub2, target, owned, got))
        for k, value in enumerate(own):
            e.w32(record + 0x4C + 4 * k, value)
    for case in cases:
        want = model_2(ways, *case[1:8])
        assert case[8] == want, f"hit 2 {case[:8]}: game.exe {case[8]}, model {want}"
    if mutate:
        for defect in MUTATIONS_2[1:]:
            assert any(model_2(ways, *case[1:8], defect=defect) != case[8] for case in cases), f"hit 2 mutation not caught: {defect}"
    state["owned"] = 1
    return cases


# ---- hit 50 -----------------------------------------------------------------------------------

MUTATIONS_50 = ("none", "le", "plus", "no_unit_hits", "par1_ignored", "always_two")


def model_50(par1, age, total, unit, defect="none"):
    """FUN_005ac800: 2 while age < total - sHitPar1 with a unit struck, else 0."""
    if defect == "always_two":
        return 2
    if not unit and defect != "no_unit_hits":
        return 0
    margin = 0 if defect == "par1_ignored" else par1
    limit = total + margin if defect == "plus" else total - margin
    return 2 if (age <= limit if defect == "le" else age < limit) else 0


def run_50(run, mutate):
    """Run FUN_005ac800 over row 475 and check the model (and its mutations)."""
    e, state = run.e, run.state
    cases = []
    row = 475
    record = run.row(row)
    assert e.r16(record + 0xE) == 50
    e.w32(run.missile + 4, row)
    own = e.r32(record + 0x4C)
    for par1 in sorted({signed(own), -1, 0, 1, 5}):
        e.w32(record + 0x4C, par1 & 0xFFFFFFFF)
        for total in (1, 20, 40):
            for age in sorted({0, 1, total - par1 - 1, total - par1, total - par1 + 1, total - 1, total}):
                if age < 0:
                    continue
                for unit in (1, 0):
                    state.update(age=age, total=total)
                    ret = e.call(0x5AC800, run.target if unit else 0, ecx=run.game, edx=run.missile)
                    cases.append((row, par1, age, total, unit, ret))
    e.w32(record + 0x4C, own)
    for case in cases:
        want = model_50(*case[1:5])
        assert case[5] == want, f"hit 50 {case}: game.exe {case[5]}, model {want}"
    if mutate:
        for defect in MUTATIONS_50[1:]:
            assert any(model_50(*case[1:5], defect=defect) != case[5] for case in cases), f"hit 50 mutation not caught: {defect}"
    return cases


def main():
    """Print every section's cases as the test's .inc; `--mutation-check` also breaks each model."""
    mutate = "--mutation-check" in sys.argv
    run = Run()
    print("// Stock game.exe 1.14d; generated by tools/emu/monster_hit_slots.py.")
    print("// Hit 56, FUN_005acc50: { row, sHitPar1, HitSubMissile1, skill valid, calc1, owner, walked, radius, sub class (-1: none) }")
    print("inline constexpr ControlCase kControlCases[] = {")
    for row, par1, sub, skill_ok, calc, owned, _hit_flags, _result_flags, got in run_56(run, mutate):
        print(f"    {{ {row}, {par1}, {sub}, {skill_ok}, {calc}, {owned}, {got[0]}, {got[1]}, {got[4]} }},")
    print("};")
    print("// Hit 12, FUN_005aa730: { row, sHitPar1, calc, data +0x28, owner, unit struck, another found, return, ring picks, radius, made }")
    print("inline constexpr ChainCase kChainCases[] = {")
    for row, par1, calc, data, owned, target, found, got in run_12(run, mutate):
        print(f"    {{ {row}, {par1}, {calc}, {data}, {owned}, {target}, {found}, {got[0]}, {got[1]}, {got[2]}, {got[3]} }},")
    print("};")
    print("// Hit 2, FUN_005a9d80: { case, row, sHitPar1, sHitPar2, sHitPar3, sub Param1, sub Param2, struck unit given, owner, spokes }")
    print("inline constexpr RingCase kRingCases[] = {")
    spokes = []
    for number, (row, par1, par2, par3, sub1, sub2, target, owned, got) in enumerate(run_2(run, mutate)):
        print(f"    {{ {number}, {row}, {par1}, {par2}, {par3}, {sub1}, {sub2}, {target}, {owned}, {len(got)} }},")
        spokes += [(number, *spoke) for spoke in got]
    print("};")
    print("// Hit 2's spokes in the order made: { case, flags, start x, start y, way x, way y, velocity, loops }")
    print("inline constexpr SpokeCase kSpokeCases[] = {")
    for number, flags, start, way, velocity, loops in spokes:
        print(f"    {{ {number}, {flags:#x}, {start[0]}, {start[1]}, {way[0]}, {way[1]}, {velocity}, {loops} }},")
    print("};")
    print("// Hit 50, FUN_005ac800: { row, sHitPar1, frames flown, total frames, a unit struck, return }")
    print("inline constexpr WiltCase kWiltCases[] = {")
    for row, par1, age, total, unit, ret in run_50(run, mutate):
        print(f"    {{ {row}, {par1}, {age}, {total}, {unit}, {ret} }},")
    print("};")
    if mutate:
        print("ok: hits 12, 2, 56 and 50 and their mutations", file=sys.stderr)


if __name__ == "__main__":
    main()
