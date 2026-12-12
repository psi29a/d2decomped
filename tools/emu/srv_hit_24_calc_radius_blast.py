# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a9bf0 (srv_hit_24_calc_radius_blast) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python srv_hit_24_calc_radius_blast.py --exe /path/to/game.exe [--count N] [--mutation-check]

# gaps-runs: FUN_005a9bf0

FUN_005a9bf0 is table slot 24 of the pSrvHitFunc table at 0x73c840 (the pointer sits
once in the image, at 0x73c8a0; skills.md pins slots 1/12/16 to known hit functions). It takes
ECX (kept across the body), EDX (the record: its +0 is a type word and +4 indexes Missiles.txt)
and one stack word, and always returns 1. A null record, a negative or out-of-range row index, a
null FUN_00552fd0 owner answer or an unusable skill id each end early with 1. Past those gates the
Missiles.txt row (+0x4c) either carries a positive word that stands in for the radius, or the body
reads the record's skill (FUN_0064a280) and level (FUN_0064a210), evaluates Skills.txt calc1 (the
word at record +0x138) through skill_calc_at over the owner and clamps the result to 1. The x/y
window of T312/T359 runs once; a 0x70-byte output record is zero-filled through FUN_00681ef0, fed
to the hit builder FUN_005a89a0 (ECX kept word, EDX owner, stack record/word/out), gets the row's
+0xa8 dword and +0xac word OR'd in at its words 0 and 1, and goes to the area walk FUN_0056bad0 as
(x, y, radius, &record, 0) with EDX on the record (its RET 0x14 pops five stack words). d2d: no
counterpart found yet; docs/research/re/srv-hit-24-calc-radius-blast.md. Without --exe,
$D2_MPQ_DIR/bin/game.exe. `--count N` runs the first N cases (case 0 is a static-type calc-path
case whose values distinguish every mutant); `--mutation-check` breaks the model one defect at a
time and requires each to fail.
"""
import argparse
import hashlib
import os
import struct
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUN = 0x5A9BF0
OWNER_LOOKUP = 0x552FD0          # fastcall on EDX, bare RET; a null answer bails the body at 0x5a9c4a
SKILL_GET = 0x64A280             # the record's skill id (missiles.md: "skill"); one stack word
LEVEL_GET = 0x64A210             # the record's level ("level"); one stack word
SKILL_CALC_AT = 0x646CA0         # skill_calc_at(unit, offset, skill, level) — nstack 4 (bolt_pick.py)
BUILD_DMG = 0x5A89A0             # hit builder: ECX kept word, EDX owner, three stack words (nstack 3)
BLAST = 0x56BAD0                 # area walk FUN_0056bad0: RET 0x14, five stack words + EDX center
ZERO_FILL = 0x681EF0             # bare RET; the caller adds 0xc (nstack 0)
GET_X, GET_Y = 0x6488C0, 0x648900
TABLES = 0x744304                # sgptDataTables: one fake struct feeds both table lookups
MS_BASE, MS_COUNT, SKILL_BASE, SKILL_COUNT = 0xB64, 0xB6C, 0xB98, 0xBA0   # Missiles.txt and Skills.txt rows
FILL_BYTES = 0x70                # the output record the body zeroes on its frame
X0, Y0 = 0x1234, 0x5678          # static-branch path fields at +0xc/+0x10 (distinct bases)
PATH_X_RET, PATH_Y_RET = 0x2222, 0x3333
KEEP_ECX = 0xAABBCCDD            # the ECX argument: kept at [ebp-0xc], passed on to builder and blast
MUTATIONS = ("static-window-off", "calc-clamp-off", "blast-axis-swapped", "or-flags-swapped", "center-regs-swapped")
mutation = None


def static_type(t):
    """The type word selects the static path fields: types 2, 4 and 5; anything else uses the helpers."""
    if mutation == "static-window-off":
        return t == 2
    return t == 2 or 3 < t < 6


def window(case, path):
    """The body's single window: (x, y) plus the helper events it fired, in call order."""
    t = case["type"]
    if static_type(t) and case["path"]:
        return X0, Y0, []                      # [path+0xc]/[path+0x10]; the static branch reads path unchecked
    if not case["path"]:
        return 0, 0, []                        # the null checks answer 0 for both halves
    return PATH_X_RET, PATH_Y_RET, [("getx", path), ("gety", path)]


def model(case, obj, path, owner):
    """FUN_005a9bf0's (events, returned dword) over the fake structs."""
    if not case["obj"]:
        return [], 1                                   # a null record bails at 0x5a9c02 with no call yet
    ident = case["id"]
    if ident < 0 or ident >= MS_COUNT:                 # the signed guard on +4 at 0x5a9c0b, then 0x5a9c19
        return [], 1
    events = []
    if case["skill_answer"] >= SKILL_COUNT:            # 0x5a9c74: an unusable getter answer ends the walk
        events += [("skill", obj), ("level", obj)]     # both getters run before the bounds check
        return events, 1
    calc_path = case["row4c"] <= 0                     # 0x5a9c56 JG: a positive row word stands in for the radius
    if calc_path:
        skill = case["skill_answer"] & 0xFFFFFFFF
        level = case["level_answer"] & 0xFFFFFFFF
        events += [("skill", obj), ("level", obj)]     # 0x5a9c59 / 0x5a9c61, both on the record
        radius = max(1, case["calc"]) if mutation != "calc-clamp-off" else case["calc"]
        events.append(("calc", owner, case["calc_word"], skill, level))   # skill_calc_at at 0x5a9ca1
    else:
        radius = case["row4c"] & 0xFFFFFFFF
    x, y, helper_events = window(case, path)           # the type window runs after the calc call
    events += helper_events
    events.append(("fill", 0, FILL_BYTES))             # the thunk zeroes the output record; the stub fills it
    events.append(("build_dmg", KEEP_ECX, owner, obj, case["param"]))     # FUN_005a89a0 at 0x5a9d31
    a8 = case["flags_a8"] & 0xFFFFFFFF
    ac = case["flags_ac"] & 0xFFFF
    if mutation == "or-flags-swapped":
        out_w0, out_w1 = ac, a8                        # the mutant ORs the two row words into each other's slot
    else:
        out_w0, out_w1 = a8, ac                        # 0x5a9d3f/0x5a9d4c merge into the record's words 0 and 1
    center = (KEEP_ECX, owner) if mutation != "center-regs-swapped" else (owner, KEEP_ECX)
    if mutation == "blast-axis-swapped":
        x, y = y, x                               # the mutant swaps the two coordinate slots
    events.append(("blast", center[0], center[1], x, y, radius & 0xFFFFFFFF, out_w0, out_w1))
    return events, 1


def ordered_cases():
    """Case 0 first (static type, calc path with a negative answer); then the sweep and the bails."""
    base = {"type": 4, "path": True, "obj": True, "id": 3, "row4c": 0, "skill_answer": 2, "level_answer": 9,
            "calc": -3, "calc_word": 0x11, "flags_a8": 0xF0000001, "flags_ac": 0x02AB, "param": 0xDEAD}
    cases = [dict(base)]
    for t in (2, 5, 0, 1, 3, 6):                       # the static pair, then the helper types incl. a >5 fall-through
        for has_path in ((True,) if t in (2, 4, 5) else (False, True)):   # the static branch reads path +0xc unchecked
            cases.append(dict(base, type=t, path=has_path))
    cases.append(dict(base, row4c=7))                 # a positive row word stands in for the radius
    cases.append(dict(base, skill_answer=SKILL_COUNT + 1))   # the getter's answer leaves the Skills range
    cases.append(dict(base, id=-1))                   # the signed guard on +4 bails first
    cases.append(dict(base, obj=False))               # null record: no hook fires at all
    return cases


def run(exe, count):
    """FUN_005a9bf0 over the case list; returns the number of cases run."""
    machine = emu.Emu(exe)
    obj = machine.alloc(0x40)                    # type at +0, Missiles row index at +4, path at +0x2c
    path = machine.alloc(0x60)                   # static types read +0xc/+0x10 off it
    owner = machine.alloc(0x40)                  # the scripted FUN_00552fd0 answer
    tables = machine.alloc(0x6000, zero=True)     # one fake struct for both table lookups
    machine.w32(TABLES, tables)
    machine.w32(tables + MS_COUNT, 16)            # counts: the body range-checks both indices against them
    machine.w32(tables + SKILL_COUNT, 16)
    row_base = tables + 0x3000                    # record arrays kept away from the struct's own fields
    skill_row_base = row_base + 16 * 0x1A4
    machine.w32(tables + MS_BASE, row_base)
    machine.w32(tables + SKILL_BASE, skill_row_base)
    script = {"owner": owner}

    def owner_lookup(current):
        """FUN_00552fd0: bare RET over EDX; a null answer bails the body at 0x5a9c4a."""
        if current.mu.reg_read(UC_X86_REG_EDX) != obj:
            raise AssertionError("the owner lookup not on the fake record")
        return script["owner"]

    def skill_get(current):
        """FUN_0064a280: one stack word (the record); the answer indexes Skills.txt."""
        if current.arg(0) != obj:
            raise AssertionError("the skill get not on the fake record")
        events.append(("skill", obj))
        return script["skill_answer"]

    def level_get(current):
        """FUN_0064a210: one stack word (the record); the answer feeds skill_calc_at."""
        if current.arg(0) != obj:
            raise AssertionError("the level get not on the fake record")
        events.append(("level", obj))
        return script["level_answer"]

    def skill_calc(current):
        """skill_calc_at(owner, calc1 word, skill, level): four stack words; clamped by the body."""
        if (current.arg(0), current.arg(2), current.arg(3)) != (script["owner"], script["skill_answer"], script["level_answer"]):
            raise AssertionError("the calc call got unexpected arguments")
        events.append(("calc", script["owner"], current.arg(1), script["skill_answer"], script["level_answer"]))
        return script["calc"]

    def zero_fill(current):
        """FUN_00681ef0 zeroes dst..dst+n; bare RET, so the caller's ADD ESP keeps the balance."""
        if current.arg(1) != 0 or current.arg(2) != FILL_BYTES:
            raise AssertionError("the fill thunk got unexpected val/n")
        events.append(("fill", current.arg(1), current.arg(2)))
        machine.mu.mem_write(current.arg(0), b"\0" * FILL_BYTES)   # the stub performs the fill in Python
        return 0

    def build_dmg(current):
        """FUN_005a89a0: ECX kept word, EDX owner, stack record and param; writes nothing here."""
        if (current.arg(0), current.arg(1)) != (obj, script["param"]):
            raise AssertionError("the builder call got unexpected stack arguments")
        events.append(("build_dmg", current.mu.reg_read(UC_X86_REG_ECX), script["owner"], obj, script["param"]))
        return 1

    def blast(current):
        """FUN_0056bad0: RET 0x14 over five stack words + EDX center; x and y top the stack."""
        out = current.arg(3)
        if current.arg(2) < 0:
            raise AssertionError("the blast radius word is negative")
        events.append(("blast", current.mu.reg_read(UC_X86_REG_ECX), current.mu.reg_read(UC_X86_REG_EDX),
                       current.arg(0), current.arg(1), current.arg(2), machine.r32(out), machine.r32(out + 4)))
        return 1

    def get_x(current):
        """d2d_path_get_x(path): scripted, since the real body raises on a null path."""
        if current.arg(0) != path:
            raise AssertionError("path_get_x not on the fake path")
        events.append(("getx", path))
        return PATH_X_RET

    def get_y(current):
        """d2d_path_get_y(path): scripted, since the real body raises on a null path."""
        if current.arg(0) != path:
            raise AssertionError("path_get_y not on the fake path")
        events.append(("gety", path))
        return PATH_Y_RET

    machine.hook(OWNER_LOOKUP, owner_lookup, 0)
    machine.hook(SKILL_GET, skill_get, 1)
    machine.hook(LEVEL_GET, level_get, 1)
    machine.hook(SKILL_CALC_AT, skill_calc, 4)
    machine.hook(ZERO_FILL, zero_fill, 0)
    machine.hook(BUILD_DMG, build_dmg, 3)
    machine.hook(BLAST, blast, 5)
    machine.hook(GET_X, get_x, 1)
    machine.hook(GET_Y, get_y, 1)

    events = []                                   # the hook closures append to this list
    run_count = 0
    for case in ordered_cases()[:count or None]:
        events.clear()
        script["owner"] = owner if case["obj"] else 0
        script["skill_answer"] = case["skill_answer"]
        script["level_answer"] = case["level_answer"]
        script["calc"] = case["calc"]
        script["param"] = case["param"]
        machine.w32(obj, case["type"])
        machine.w32(obj + 4, case["id"] & 0xFFFFFFFF)
        machine.w32(obj + 0x2C, path if case["path"] else 0)
        machine.w32(path + 0xC, X0)
        machine.w32(path + 0x10, Y0)
        if 0 <= case["id"] < MS_COUNT:            # keep the fake tables inside the allocation on bail cases
            row = row_base + case["id"] * 0x1A4
            machine.w32(row + 0x4C, case["row4c"])
            machine.w32(row + 0xA8, case["flags_a8"])
            machine.mu.mem_write(row + 0xAC, struct.pack("<H", case["flags_ac"] & 0xFFFF))
        if 0 <= case["skill_answer"] < SKILL_COUNT:
            skill_row = skill_row_base + case["skill_answer"] * 0x23C
            machine.w32(skill_row + 0x138, case["calc_word"])
        seen = machine.call(FUN, case["param"], ecx=KEEP_ECX, edx=obj if case["obj"] else 0, limit=400000)
        want_events, want_ret = model(case, obj, path, owner)
        if list(events) != want_events:
            raise AssertionError(f"FUN_005a9bf0 {case}: events game.exe {list(events)}, model {want_events}")
        if seen != want_ret:
            raise AssertionError(f"FUN_005a9bf0 {case}: returns {seen:#x}, model {want_ret:#x}")
        run_count += 1
    return run_count


def main():
    """Parse the arguments, verify game.exe, run and optionally run the mutations."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path(os.environ.get("D2_MPQ_DIR", ".")) / "bin" / "game.exe")
    parser.add_argument("--count", type=int, default=0, help="run only the first N cases (0: all)")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {run(str(args.exe), args.count)} FUN_005a9bf0 cases")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                run(str(args.exe), args.count)
            except AssertionError:
                print(f"caught: {name}")
            else:
                print(f"NOT CAUGHT: {name}")
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())