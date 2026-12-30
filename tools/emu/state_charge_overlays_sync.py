# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004d9480 (state_charge_overlays_sync) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_charge_overlays_sync.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004d9480

FUN_004d9480 (0x004d9480..0x004d962f, 432 bytes) is fastcall(unit, state_id).
It validates state_id against sgpt->states_count ([+0xc4]), looks up the 60-byte
state row at sgpt->states_table ([+0xbc]), fetches the unit's state statlist
(FUN_006256b0) and reads stats 0xa9 (charges), 0x15e (skill_id), 0x15f (slvl)
via FUN_00625d00, computes max_charges via skill_calc_at (FUN_00646ca0) using
skills row [+0x13c], clamps both max_charges and charges to the first overlay
span (hi1-lo1+1), and syncs both overlay ranges [row+2..row+4] and
[row+6..row+8] by removing non-target rows (FUN_0046f0c0) and adding the target
row (FUN_00470390) when absent (FUN_0046e100 == 0).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004D9480
STATLIST_FN = 0x006256B0
STAT_GET_FN = 0x00625D00
CALC_FN = 0x00646CA0
OV_REMOVE_FN = 0x0046F0C0
OV_HAS_FN = 0x0046E100
OV_ADD_FN = 0x00470390
G_SGPT = 0x00744304
STATE_STRIDE = 60
SKILL_STRIDE = 0x23C
LIMIT = 30000


def c_div(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


class Rig:
    def __init__(self, machine):
        self.case = None
        self.events = []
        machine.hook(STATLIST_FN, self._on_statlist, 2)
        machine.hook(STAT_GET_FN, self._on_stat_get, 3)
        machine.hook(CALC_FN, self._on_calc, 4)
        machine.hook(OV_REMOVE_FN, self._on_remove, 1)
        machine.hook(OV_HAS_FN, self._on_has, 0)
        machine.hook(OV_ADD_FN, self._on_add, 6)

    def reset(self, case):
        self.case = case
        self.events = []

    def _on_statlist(self, e):
        return self.case["slist_ptr"]

    def _on_stat_get(self, e):
        stat = e.arg(1)
        if stat == 0xA9:
            return self.case["charges"] & 0xFFFFFFFF
        if stat == 0x15E:
            return self.case["skill_id"] & 0xFFFFFFFF
        if stat == 0x15F:
            return self.case["slvl"] & 0xFFFFFFFF
        return 0

    def _on_calc(self, e):
        self.events.append(("calc", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.case["max_charges"] & 0xFFFFFFFF

    def _on_remove(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("rem", unit, edx, e.arg(0)))
        return 0

    def _on_has(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        ov = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("has", unit, ov))
        return 1 if ov in self.case["present_ovs"] else 0

    def _on_add(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        ov = e.mu.reg_read(UC_X86_REG_EDX)
        args = tuple(e.arg(i) for i in range(6))
        self.events.append(("add", unit, ov, args))
        return 0


def run_case(machine, rig, case):
    rig.reset(case)
    sgpt = machine.alloc(0xC00)
    states_tbl = machine.alloc(max(case["n_states"], 1) * STATE_STRIDE)
    skills_tbl = machine.alloc(max(case["n_skills"], 1) * SKILL_STRIDE)
    machine.w32(sgpt + 0xBC, states_tbl)
    machine.w32(sgpt + 0xC4, case["n_states"])
    machine.w32(sgpt + 0xB98, skills_tbl)
    machine.w32(sgpt + 0xBA0, case["n_skills"])
    machine.w32(G_SGPT, sgpt)
    if 0 <= case["state_id"] < case["n_states"]:
        row = states_tbl + case["state_id"] * STATE_STRIDE
        machine.mu.mem_write(row + 2, struct.pack("<hhhh", case["lo1"], case["hi1"], case["lo2"], case["hi2"]))
    if 0 <= case["skill_id"] < case["n_skills"]:
        srow = skills_tbl + case["skill_id"] * SKILL_STRIDE
        machine.w32(srow + 0x13C, case["calc_expr"])
    machine.call(FUNC, ecx=case["unit"], edx=case["state_id"] & 0xFFFFFFFF, limit=LIMIT, require_return=True)
    return rig.events


def predict(case):
    if case["state_id"] < 0 or case["state_id"] >= case["n_states"]:
        return []
    if case["slist_ptr"] == 0:
        return []
    if case["skill_id"] < 0 or case["skill_id"] >= case["n_skills"]:
        return []
    events = [("calc", case["unit"], case["calc_expr"], case["skill_id"], case["slvl"])]
    max_c = case["max_charges"]
    if max_c <= 0:
        return events
    charges = case["charges"]
    lo1, hi1 = case["lo1"], case["hi1"]
    span1 = hi1 - lo1 + 1
    if max_c >= span1:
        max_c = span1
    if charges >= span1:
        charges = span1
    if lo1 >= 0 and hi1 >= lo1:
        t1 = c_div((charges - 1) * span1, max_c)
        if span1 > 0:
            for i in range(span1):
                ov = lo1 + i
                if i != t1:
                    events.append(("rem", case["unit"], 0, ov))
                else:
                    events.append(("has", case["unit"], ov))
                    if ov not in case["present_ovs"]:
                        events.append(("add", case["unit"], ov, (3, 0, 0, 0, 0, 0)))
    lo2, hi2 = case["lo2"], case["hi2"]
    if lo2 >= 0 and hi2 >= lo2:
        span2 = hi2 - lo2 + 1
        t2 = c_div((charges - 1) * span2, max_c)
        if span2 > 0:
            for i in range(span2):
                ov = lo2 + i
                if i != t2:
                    events.append(("rem", case["unit"], 0, ov))
                else:
                    events.append(("has", case["unit"], ov))
                    if ov not in case["present_ovs"]:
                        events.append(("add", case["unit"], ov, (3, 0, 0, 0, 0, 0)))
    return events


def mutated_predict(name, case):
    if case["state_id"] < 0 or case["state_id"] >= case["n_states"] or case["slist_ptr"] == 0:
        return []
    if case["skill_id"] < 0 or case["skill_id"] >= case["n_skills"]:
        return []
    events = [("calc", case["unit"], case["calc_expr"], case["skill_id"], case["slvl"])]
    max_c = case["max_charges"]
    if max_c <= 0:
        return events
    charges = case["charges"]
    lo1, hi1 = case["lo1"], case["hi1"]
    span1 = hi1 - lo1 + 1
    if name != "no_clamp_max" and max_c >= span1:
        max_c = span1
    if name != "no_clamp_charges" and charges >= span1:
        charges = span1
    if lo1 >= 0 and hi1 >= lo1:
        num = (charges * span1) if name == "no_minus_one" else ((charges - 1) * span1)
        t1 = c_div(num, max_c)
        for i in range(span1):
            ov = lo1 + i
            if i != t1:
                events.append(("rem", case["unit"], 0, ov))
            else:
                events.append(("has", case["unit"], ov))
                if name == "always_add" or ov not in case["present_ovs"]:
                    add_flag = 2 if name == "wrong_add_flag" else 3
                    events.append(("add", case["unit"], ov, (add_flag, 0, 0, 0, 0, 0)))
    lo2, hi2 = case["lo2"], case["hi2"]
    if name != "skip_second_range" and lo2 >= 0 and hi2 >= lo2:
        span2 = hi2 - lo2 + 1
        t2 = c_div((charges - 1) * span2, max_c)
        for i in range(span2):
            ov = lo2 + i
            if i != t2:
                events.append(("rem", case["unit"], 0, ov))
            else:
                events.append(("has", case["unit"], ov))
                if ov not in case["present_ovs"]:
                    events.append(("add", case["unit"], ov, (3, 0, 0, 0, 0, 0)))
    return events


MUTATIONS = {
    "no_clamp_max": "does not clamp max_charges to span1",
    "no_clamp_charges": "does not clamp charges to span1",
    "no_minus_one": "uses charges*span/max instead of (charges-1)*span/max",
    "always_add": "adds overlay even when gfx_has_overlay returns 1",
    "wrong_add_flag": "passes 2 instead of 3 to FUN_00470390",
    "skip_second_range": "skips second overlay range [row+6..row+8]",
}

FIXED_CASES = [
    {"unit": 0x1000, "state_id": -1, "n_states": 5, "slist_ptr": 0x2000, "skill_id": 1, "n_skills": 5,
     "slvl": 3, "calc_expr": 0x42, "charges": 2, "max_charges": 3, "lo1": 10, "hi1": 12, "lo2": 20, "hi2": 22, "present_ovs": set()},
    {"unit": 0x1000, "state_id": 2, "n_states": 5, "slist_ptr": 0, "skill_id": 1, "n_skills": 5,
     "slvl": 3, "calc_expr": 0x42, "charges": 2, "max_charges": 3, "lo1": 10, "hi1": 12, "lo2": 20, "hi2": 22, "present_ovs": set()},
    {"unit": 0x1000, "state_id": 2, "n_states": 5, "slist_ptr": 0x2000, "skill_id": 1, "n_skills": 5,
     "slvl": 3, "calc_expr": 0x42, "charges": 2, "max_charges": 0, "lo1": 10, "hi1": 12, "lo2": 20, "hi2": 22, "present_ovs": set()},
    {"unit": 0x1000, "state_id": 2, "n_states": 5, "slist_ptr": 0x2000, "skill_id": 1, "n_skills": 5,
     "slvl": 3, "calc_expr": 0x42, "charges": 2, "max_charges": 3, "lo1": 10, "hi1": 12, "lo2": 20, "hi2": 21, "present_ovs": {11}},
    {"unit": 0x1000, "state_id": 2, "n_states": 5, "slist_ptr": 0x2000, "skill_id": 1, "n_skills": 5,
     "slvl": 3, "calc_expr": 0x42, "charges": 6, "max_charges": 8, "lo1": 10, "hi1": 12, "lo2": 30, "hi2": 33, "present_ovs": set()},
    {"unit": 0x1000, "state_id": 2, "n_states": 5, "slist_ptr": 0x2000, "skill_id": 1, "n_skills": 5,
     "slvl": 3, "calc_expr": 0x42, "charges": 2, "max_charges": 6, "lo1": 10, "hi1": 12, "lo2": -1, "hi2": -1, "present_ovs": set()},
]


def make_case(rng):
    lo1 = rng.choice([-1, 10, 15])
    hi1 = lo1 + rng.randint(0, 3) if lo1 >= 0 else -1
    lo2 = rng.choice([-1, 20, 30])
    hi2 = lo2 + rng.randint(-1, 3) if lo2 >= 0 else -1
    return {
        "unit": 0x1000,
        "state_id": rng.choice([-1, 0, 2, 5]),
        "n_states": 5,
        "slist_ptr": rng.choice([0, 0x2000, 0x2000]),
        "skill_id": rng.choice([-1, 0, 2, 5]),
        "n_skills": 5,
        "slvl": rng.randint(1, 20),
        "calc_expr": rng.randint(1, 500),
        "charges": rng.randint(1, 6),
        "max_charges": rng.randint(0, 6),
        "lo1": lo1,
        "hi1": hi1,
        "lo2": lo2,
        "hi2": hi2,
        "present_ovs": {ov for ov in range(10, 35) if rng.random() < 0.3},
    }


def frozen_rows(machine, rig, count, seed):
    """game.exe's shown rows as tests/stacked_overlays_cases.inc lines: overlay1..4, stat 169, max, front, back."""
    rng = random.Random(seed)
    lines = []
    for index in range(count):
        first = rng.choice([-1, 100, 100, 100])
        last = -1 if first < 0 else first + rng.choice([4, rng.randint(0, 4)])
        back = rng.choice([-1, 200, 200, 200])
        back_last = -1 if back < 0 else back + rng.choice([4, rng.randint(-1, 5)])
        charges, most = rng.randint(0, 9), rng.randint(0, 9)
        if index < 15:   # stock: two runs of five, 1..5 charges under a max of 3, 5 or 8
            first, last, back, back_last = 260, 264, 277, 281
            charges, most = 1 + index % 5, (3, 5, 8)[index // 5]
        case = {"unit": 0x1000, "state_id": 2, "n_states": 5, "slist_ptr": 0x2000, "skill_id": 1, "n_skills": 5,
                "slvl": 3, "calc_expr": 0x42, "charges": charges, "max_charges": most,
                "lo1": first, "hi1": last, "lo2": back, "hi2": back_last, "present_ovs": set()}
        added = [event[2] for event in run_case(machine, rig, case) if event[0] == "add"]
        front_shown = next((row for row in added if first >= 0 and first <= row <= last), -1)
        back_shown = next((row for row in added if back >= 0 and back <= row <= back_last), -1)
        lines.append(f"{{ {first}, {last}, {back}, {back_last}, {charges}, {most}, {front_shown}, {back_shown} }},")
    return lines


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=477)
    ap.add_argument("--mutation-check", action="store_true")
    ap.add_argument("--cases", help="write the rows game.exe shows as a C++ include")
    ap.add_argument("--rows", type=int, default=400)
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    rig = Rig(machine)
    actuals = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, rig, case)
        exp = predict(case)
        actuals.append((case, actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.cases and not fails:
        lines = frozen_rows(machine, rig, args.rows, args.seed)
        Path(args.cases).write_text("// Written by tools/emu/state_charge_overlays_sync.py --cases; game.exe's FUN_004d9480.\n"
                                    + "\n".join(lines) + "\n")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: state_charge_overlays_sync ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
