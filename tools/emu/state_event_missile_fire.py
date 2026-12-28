# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e3d70 (state_event_missile_fire) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_event_missile_fire.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004e3d70

FUN_004e3d70 (0x004e3d70..0x004e3ea7, 312 bytes) is fastcall(event_flag, unit)
plus 4 stack args (target_unit, unused, skill_id, slvl; ret 0x10). It returns 0
unless event_flag == 0, unit != 0, target_unit != 0, caster = FUN_004639d0(
target_unit) != 0, FUN_00465c60(unit, caster) != 0, byte[FUN_0046ace0([target+4]
)+5] & [0x6ce26c] != 0, srow = skill_row(skill_id) != 0, and missile_id =
s16[srow+0xea] is in [0, sgpt->missiles_count). It then zeroes a 0x5c-byte
spawn block, populates flags=0x20, owner/src=unit, missile_id, caster (x, y)
from FUN_0045adf0/FUN_0045ae20, skill_id, slvl, calls FUN_004cd540(&block),
optionally adds overlay s16[srow+0x110] via FUN_00470390(flag=2) if in
[0, sgpt->overlays_count), and returns 1.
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
FUNC = 0x004E3D70
CASTER_FN = 0x004639D0
CHECK_FN = 0x00465C60
STAT_ROW_FN = 0x0046ACE0
SKILL_ROW_FN = 0x0045C4B0
GET_X_FN = 0x0045ADF0
GET_Y_FN = 0x0045AE20
SPAWN_FN = 0x004CD540
OV_ADD_FN = 0x00470390
G_SGPT = 0x00744304
G_MASK = 0x006CE26C
LIMIT = 15000


class Rig:
    def __init__(self, machine):
        self.case = None
        self.stat_row_ptr = 0
        self.srow_ptr = 0
        self.spawns = []
        self.overlays = []
        machine.hook(CASTER_FN, lambda e: self.case["caster"], 0)
        machine.hook(CHECK_FN, lambda e: self.case["check_ok"], 0)
        machine.hook(STAT_ROW_FN, lambda e: self.stat_row_ptr, 0)
        machine.hook(SKILL_ROW_FN, lambda e: self.srow_ptr, 0)
        machine.hook(GET_X_FN, lambda e: self.case["cx"] & 0xFFFFFFFF, 0)
        machine.hook(GET_Y_FN, lambda e: self.case["cy"] & 0xFFFFFFFF, 0)
        machine.hook(SPAWN_FN, self._on_spawn, 0)
        machine.hook(OV_ADD_FN, self._on_ov, 6)

    def reset(self, case, stat_row_ptr, srow_ptr):
        self.case = case
        self.stat_row_ptr = stat_row_ptr
        self.srow_ptr = srow_ptr
        self.spawns = []
        self.overlays = []

    def _on_spawn(self, e):
        blk = e.read(e.mu.reg_read(UC_X86_REG_ECX), 0x5C)
        self.spawns.append(blk)
        return 0

    def _on_ov(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        ov = e.mu.reg_read(UC_X86_REG_EDX)
        args = tuple(e.arg(i) for i in range(6))
        self.overlays.append((unit, ov, args))
        return 0


def run_case(machine, rig, case):
    mask = machine.mu.mem_read(G_MASK, 1)[0]
    sgpt = machine.alloc(0xC00)
    machine.w32(sgpt + 0xB6C, case["n_missiles"])
    machine.w32(sgpt + 0xBC0, case["n_overlays"])
    machine.w32(G_SGPT, sgpt)

    target = machine.alloc(0x20) if case["target_nonnull"] else 0
    if target:
        machine.w32(target + 4, 0x77)
    stat_row = machine.alloc(0x20)
    machine.mu.mem_write(stat_row + 5, bytes([mask if case["mask_ok"] else (0xFF ^ mask)]))
    srow = machine.alloc(0x140) if case["srow_nonnull"] else 0
    if srow:
        machine.mu.mem_write(srow + 0xEA, struct.pack("<h", case["missile_id"]))
        machine.mu.mem_write(srow + 0x110, struct.pack("<h", case["ov_id"]))

    rig.reset(case, stat_row, srow)
    eax = machine.call(
        FUNC,
        target, 0, case["skill_id"], case["slvl"],
        ecx=case["event_flag"],
        edx=case["unit"],
        limit=LIMIT,
        require_return=True,
    )
    return eax, rig.spawns, rig.overlays


def build_block(case):
    b = bytearray(0x5C)
    struct.pack_into("<I", b, 0x00, 0x20)
    struct.pack_into("<I", b, 0x04, case["unit"])
    struct.pack_into("<I", b, 0x08, case["unit"])
    struct.pack_into("<i", b, 0x10, case["missile_id"])
    struct.pack_into("<I", b, 0x1C, case["cx"] & 0xFFFFFFFF)
    struct.pack_into("<I", b, 0x20, case["cy"] & 0xFFFFFFFF)
    struct.pack_into("<I", b, 0x2C, case["skill_id"])
    struct.pack_into("<I", b, 0x30, case["slvl"])
    return bytes(b)


def predict(case):
    if (
        case["event_flag"] != 0
        or case["unit"] == 0
        or not case["target_nonnull"]
        or case["caster"] == 0
        or case["check_ok"] == 0
        or not case["mask_ok"]
        or not case["srow_nonnull"]
        or case["missile_id"] < 0
        or case["missile_id"] >= case["n_missiles"]
    ):
        return 0, [], []
    ovs = []
    if 0 <= case["ov_id"] < case["n_overlays"]:
        ovs.append((case["unit"], case["ov_id"], (2, 0, 0, 0, 0, 0)))
    return 1, [build_block(case)], ovs


def mutated_predict(name, case):
    ret, spawns, ovs = predict(case)
    if name == "allow_nonzero_event" and case["event_flag"] != 0:
        return 1, [build_block(case)], []
    if name == "skip_mask_check" and not case["mask_ok"] and case["event_flag"] == 0 and case["unit"] != 0:
        return 1, [build_block(case)], []
    if name == "wrong_spawn_flags" and spawns:
        b = bytearray(spawns[0])
        struct.pack_into("<I", b, 0x00, 0x10)
        return ret, [bytes(b)], ovs
    if name == "swap_xy" and spawns:
        b = bytearray(spawns[0])
        struct.pack_into("<I", b, 0x1C, case["cy"] & 0xFFFFFFFF)
        struct.pack_into("<I", b, 0x20, case["cx"] & 0xFFFFFFFF)
        return ret, [bytes(b)], ovs
    if name == "skip_overlay" and ovs:
        return ret, spawns, []
    if name == "wrong_ov_flag" and ovs:
        u, ov, _ = ovs[0]
        return ret, spawns, [(u, ov, (3, 0, 0, 0, 0, 0))]
    return ret, spawns, ovs


MUTATIONS = {
    "allow_nonzero_event": "does not reject non-zero event_flag",
    "skip_mask_check": "ignores [0x6ce26c] bitmask check",
    "wrong_spawn_flags": "writes 0x10 instead of 0x20 to spawn block +0x00",
    "swap_xy": "swaps caster x and y in spawn block +0x1c/+0x20",
    "skip_overlay": "does not call FUN_00470390 for valid overlay",
    "wrong_ov_flag": "passes 3 instead of 2 to FUN_00470390",
}

FIXED_CASES = [
    {"event_flag": 1, "unit": 0x100, "target_nonnull": True, "caster": 0x200, "check_ok": 1, "mask_ok": True,
     "srow_nonnull": True, "missile_id": 5, "n_missiles": 20, "ov_id": 3, "n_overlays": 10, "skill_id": 40, "slvl": 5, "cx": 10, "cy": 20},
    {"event_flag": 0, "unit": 0x100, "target_nonnull": True, "caster": 0x200, "check_ok": 1, "mask_ok": False,
     "srow_nonnull": True, "missile_id": 5, "n_missiles": 20, "ov_id": 3, "n_overlays": 10, "skill_id": 40, "slvl": 5, "cx": 10, "cy": 20},
    {"event_flag": 0, "unit": 0x100, "target_nonnull": True, "caster": 0x200, "check_ok": 1, "mask_ok": True,
     "srow_nonnull": True, "missile_id": 5, "n_missiles": 20, "ov_id": 3, "n_overlays": 10, "skill_id": 40, "slvl": 5, "cx": 111, "cy": 222},
    {"event_flag": 0, "unit": 0x100, "target_nonnull": True, "caster": 0x200, "check_ok": 1, "mask_ok": True,
     "srow_nonnull": True, "missile_id": 5, "n_missiles": 20, "ov_id": -1, "n_overlays": 10, "skill_id": 40, "slvl": 5, "cx": 10, "cy": 20},
    {"event_flag": 0, "unit": 0x100, "target_nonnull": True, "caster": 0x200, "check_ok": 1, "mask_ok": True,
     "srow_nonnull": True, "missile_id": 20, "n_missiles": 20, "ov_id": 3, "n_overlays": 10, "skill_id": 40, "slvl": 5, "cx": 10, "cy": 20},
]


def make_case(rng):
    return {
        "event_flag": rng.choice([0, 0, 0, 1]),
        "unit": rng.choice([0, 0x1000, 0x2000]),
        "target_nonnull": rng.choice([True, True, False]),
        "caster": rng.choice([0, 0x3000, 0x4000]),
        "check_ok": rng.choice([0, 1, 1]),
        "mask_ok": rng.choice([True, True, False]),
        "srow_nonnull": rng.choice([True, True, False]),
        "missile_id": rng.choice([-1, 0, 5, 19, 20]),
        "n_missiles": 20,
        "ov_id": rng.choice([-1, 0, 4, 10]),
        "n_overlays": 10,
        "skill_id": rng.randint(1, 200),
        "slvl": rng.randint(1, 20),
        "cx": rng.randint(0, 10000),
        "cy": rng.randint(0, 10000),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=478)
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
    print(f"PASS: state_event_missile_fire ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
