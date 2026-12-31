# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045d5e0 (scmd_skill_client_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scmd_skill_client_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0045d5e0

FUN_0045d5e0 (0x0045d5e0..0x0045d691, 178 bytes) takes a server packet pointer
in ECX. It looks up caster via client_unit_find (FUN_00463990(id=[pkt+7],
type=u8[pkt+6])), returning early if null; looks up target via
client_unit_find(id=[pkt+0xc], type=u8[pkt+0xb]); validates skill_id=s16[pkt+2]
against [0, sgpt->skills_count) and row = sgpt->skills_table + skill_id*0x23c;
and dispatches to skill_client_start (FUN_004c6ac0) if (byte[row+4] & [0x6ce270])
is non-zero, else FUN_004c6930, with (ecx=caster, edx=target, stack=[skill_id,
s16[pkt+4], u32[pkt+0x10], u32[pkt+0x14], u8[pkt+1]]).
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
FUNC = 0x0045D5E0
FIND_UNIT_FN = 0x00463990
START_A_FN = 0x004C6AC0
START_B_FN = 0x004C6930
G_SGPT = 0x00744304
G_FLAG_MASK = 0x006CE270
ROW_STRIDE = 0x23C
LIMIT = 5000


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.case = None
        self.finds = []
        self.dispatches = []
        machine.hook(FIND_UNIT_FN, self._on_find, 0)
        machine.hook(START_A_FN, lambda e: self._on_dispatch("start_a", e), 5)
        machine.hook(START_B_FN, lambda e: self._on_dispatch("start_b", e), 5)

    def reset(self, case):
        self.case = case
        self.finds = []
        self.dispatches = []

    def _on_find(self, e):
        uid = e.mu.reg_read(UC_X86_REG_ECX)
        utype = e.mu.reg_read(UC_X86_REG_EDX)
        self.finds.append((utype, uid))
        return self.case["caster_ptr"] if len(self.finds) == 1 else self.case["target_ptr"]

    def _on_dispatch(self, tag, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        args = tuple(e.arg(i) for i in range(5))
        self.dispatches.append((tag, ecx, edx, args))
        return 0


def run_case(machine, rig, case):
    rig.reset(case)
    mask = machine.mu.mem_read(G_FLAG_MASK, 1)[0]
    sgpt = machine.alloc(0xC00)
    tbl = machine.alloc(max(case["n_skills"], 1) * ROW_STRIDE)
    machine.w32(sgpt + 0xB98, tbl)
    machine.w32(sgpt + 0xBA0, case["n_skills"])
    machine.w32(G_SGPT, sgpt)
    if 0 <= case["skill_id"] < case["n_skills"]:
        row_byte = mask if case["flag_on"] else (0xFF ^ mask)
        machine.mu.mem_write(tbl + case["skill_id"] * ROW_STRIDE + 4, bytes([row_byte]))

    pkt = machine.alloc(0x20)
    raw = struct.pack(
        "<BBhhBIBIII",
        0x4C,
        case["lvl"],
        case["skill_id"],
        case["param_w"],
        case["caster_type"],
        case["caster_id"],
        case["target_type"],
        case["target_id"],
        case["arg_x"],
        case["arg_y"],
    )
    machine.mu.mem_write(pkt, raw)
    machine.call(FUNC, ecx=pkt, limit=LIMIT, require_return=True)
    return rig.finds, rig.dispatches


def predict(case):
    finds = [(case["caster_type"], case["caster_id"])]
    if case["caster_ptr"] == 0:
        return finds, []
    finds.append((case["target_type"], case["target_id"]))
    if case["skill_id"] < 0 or case["skill_id"] >= case["n_skills"]:
        return finds, []
    tag = "start_a" if case["flag_on"] else "start_b"
    args = (
        case["skill_id"] & 0xFFFFFFFF,
        case["param_w"] & 0xFFFFFFFF,
        case["arg_x"],
        case["arg_y"],
        case["lvl"],
    )
    return finds, [(tag, case["caster_ptr"], case["target_ptr"], args)]


def mutated_predict(name, case):
    finds, disp = predict(case)
    if name == "swap_targets" and disp:
        tag, c, t, args = disp[0]
        disp = [("start_b" if tag == "start_a" else "start_a", c, t, args)]
    elif name == "zero_extend_param_w" and disp:
        tag, c, t, args = disp[0]
        disp = [(tag, c, t, (args[0], case["param_w"] & 0xFFFF, args[2], args[3], args[4]))]
    elif name == "allow_oob_skill" and case["caster_ptr"] != 0 and case["skill_id"] == case["n_skills"]:
        args = (case["skill_id"] & 0xFFFFFFFF, case["param_w"] & 0xFFFFFFFF, case["arg_x"], case["arg_y"], case["lvl"])
        disp = [("start_a", case["caster_ptr"], case["target_ptr"], args)]
    elif name == "still_find_target_on_null_caster" and case["caster_ptr"] == 0:
        finds = finds + [(case["target_type"], case["target_id"])]
    elif name == "swap_xy" and disp:
        tag, c, t, args = disp[0]
        disp = [(tag, c, t, (args[0], args[1], args[3], args[2], args[4]))]
    elif name == "drop_lvl" and disp:
        tag, c, t, args = disp[0]
        disp = [(tag, c, t, (args[0], args[1], args[2], args[3], 0))]
    return finds, disp


MUTATIONS = {
    "swap_targets": "swaps FUN_004c6ac0 and FUN_004c6930 dispatch",
    "zero_extend_param_w": "zero-extends s16[pkt+4] instead of sign-extending",
    "allow_oob_skill": "allows skill_id == skills_count",
    "still_find_target_on_null_caster": "looks up target even when caster is null",
    "swap_xy": "swaps u32[pkt+0x10] and u32[pkt+0x14]",
    "drop_lvl": "passes 0 instead of u8[pkt+1]",
}

FIXED_CASES = [
    {"caster_type": 0, "caster_id": 1, "target_type": 1, "target_id": 2, "caster_ptr": 0, "target_ptr": 0x200,
     "skill_id": 3, "param_w": 5, "arg_x": 10, "arg_y": 20, "lvl": 7, "n_skills": 10, "flag_on": True},
    {"caster_type": 0, "caster_id": 1, "target_type": 1, "target_id": 2, "caster_ptr": 0x100, "target_ptr": 0x200,
     "skill_id": -1, "param_w": 5, "arg_x": 10, "arg_y": 20, "lvl": 7, "n_skills": 10, "flag_on": True},
    {"caster_type": 0, "caster_id": 1, "target_type": 1, "target_id": 2, "caster_ptr": 0x100, "target_ptr": 0x200,
     "skill_id": 10, "param_w": 5, "arg_x": 10, "arg_y": 20, "lvl": 7, "n_skills": 10, "flag_on": True},
    {"caster_type": 0, "caster_id": 11, "target_type": 1, "target_id": 22, "caster_ptr": 0x100, "target_ptr": 0x200,
     "skill_id": 4, "param_w": -3, "arg_x": 0x1111, "arg_y": 0x2222, "lvl": 15, "n_skills": 10, "flag_on": True},
    {"caster_type": 2, "caster_id": 33, "target_type": 3, "target_id": 44, "caster_ptr": 0x300, "target_ptr": 0,
     "skill_id": 0, "param_w": 9, "arg_x": 0x3333, "arg_y": 0x4444, "lvl": 1, "n_skills": 10, "flag_on": False},
]


def make_case(rng):
    n = 12
    return {
        "caster_type": rng.randint(0, 5),
        "caster_id": rng.randrange(1 << 32),
        "target_type": rng.randint(0, 5),
        "target_id": rng.randrange(1 << 32),
        "caster_ptr": rng.choice([0, 0x1000, 0x2000]),
        "target_ptr": rng.choice([0, 0x3000, 0x4000]),
        "skill_id": rng.choice([-2, -1, 0, 1, 5, 11, 12, 15]),
        "param_w": rng.choice([-10, -1, 0, 1, 50]),
        "arg_x": rng.randrange(1 << 32),
        "arg_y": rng.randrange(1 << 32),
        "lvl": rng.randint(0, 255),
        "n_skills": n,
        "flag_on": rng.choice([True, False]),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=475)
    ap.add_argument("--mutation-check", action="store_true")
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

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: scmd_skill_client_dispatch ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
