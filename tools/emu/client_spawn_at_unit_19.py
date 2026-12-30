# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046b3c0 (client_spawn_at_unit_19) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_spawn_at_unit_19.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046b3c0

FUN_0046b3c0 takes a unit in ECX (plain RET). When null it returns immediately.
Otherwise it resolves the unit's (x, y) coordinates: for static-path unit types
2, 4, and 5 it reads [path+0xc] and [path+0x10]; for other types it calls
path_get_y (FUN_00648900) and path_get_x (FUN_006488c0) when [unit+0x2c] is
non-null, else 0. It then calls FUN_004cdb40(ECX=unit, EDX=0x25a, x, y, 0, 1)
and, when that returns a non-null missile, calls missile_set_data_28
(FUN_0064a710) with (missile, 0x19).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x46B3C0
PATH_GET_Y = 0x648900
PATH_GET_X = 0x6488C0
SPAWN_FN = 0x4CDB40
SET_DATA_28 = 0x64A710
LIMIT = 1500


class Rig:
    def __init__(self, machine, dyn_x, dyn_y, spawned):
        self.reset(dyn_x, dyn_y, spawned)
        machine.hook(PATH_GET_Y, self.on_y, 1)
        machine.hook(PATH_GET_X, self.on_x, 1)
        machine.hook(SPAWN_FN, self.on_spawn, 4)
        machine.hook(SET_DATA_28, self.on_set28, 2)

    def reset(self, dyn_x, dyn_y, spawned):
        self.dyn_x = dyn_x
        self.dyn_y = dyn_y
        self.spawned = spawned
        self.log = []

    def on_y(self, e):
        self.log.append(("y", e.arg(0)))
        return self.dyn_y & 0xFFFFFFFF

    def on_x(self, e):
        self.log.append(("x", e.arg(0)))
        return self.dyn_x & 0xFFFFFFFF

    def on_spawn(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.log.append(("spawn", ecx, edx, e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.spawned & 0xFFFFFFFF

    def on_set28(self, e):
        self.log.append(("set28", e.arg(0), e.arg(1)))
        return 0


def predict(case, unit, path):
    if unit == 0:
        return []
    log = []
    if case["utype"] in (2, 4, 5):
        y = case["stat_y"] & 0xFFFFFFFF
        x = case["stat_x"] & 0xFFFFFFFF
    else:
        if path != 0:
            log.append(("y", path))
            y = case["dyn_y"] & 0xFFFFFFFF
            log.append(("x", path))
            x = case["dyn_x"] & 0xFFFFFFFF
        else:
            x, y = 0, 0
    log.append(("spawn", unit, 0x25A, x, y, 0, 1))
    if case["spawned"] != 0:
        log.append(("set28", case["spawned"] & 0xFFFFFFFF, 0x19))
    return log


MUTATIONS = {
    "xy_swapped": "x and y are swapped in the spawn call",
    "type_5_dynamic": "unit type 5 uses dynamic path getters instead of static offsets",
    "wrong_missile_id": "spawn uses 0x25b instead of 0x25a",
    "null_spawn_sets_28": "missile_set_data_28 is called even when spawn returns 0",
    "wrong_data_28_val": "missile_set_data_28 receives 0x18 instead of 0x19",
}


def mutated_predict(name, case, unit, path):
    if unit == 0:
        return []
    log = []
    static_types = (2, 4) if name == "type_5_dynamic" else (2, 4, 5)
    if case["utype"] in static_types:
        y = case["stat_y"] & 0xFFFFFFFF
        x = case["stat_x"] & 0xFFFFFFFF
    else:
        if path != 0:
            log.append(("y", path))
            y = case["dyn_y"] & 0xFFFFFFFF
            log.append(("x", path))
            x = case["dyn_x"] & 0xFFFFFFFF
        else:
            x, y = 0, 0
    if name == "xy_swapped":
        x, y = y, x
    mid = 0x25B if name == "wrong_missile_id" else 0x25A
    log.append(("spawn", unit, mid, x, y, 0, 1))
    if case["spawned"] != 0 or name == "null_spawn_sets_28":
        val = 0x18 if name == "wrong_data_28_val" else 0x19
        log.append(("set28", case["spawned"] & 0xFFFFFFFF, val))
    return log


FIXED_CASES = [
    {"null": True, "utype": 0, "has_path": False, "stat_x": 0, "stat_y": 0, "dyn_x": 0, "dyn_y": 0, "spawned": 0},
    {"null": False, "utype": 2, "has_path": True, "stat_x": 100, "stat_y": 200, "dyn_x": 1, "dyn_y": 2, "spawned": 0x9000},
    {"null": False, "utype": 5, "has_path": True, "stat_x": 300, "stat_y": 400, "dyn_x": 1, "dyn_y": 2, "spawned": 0x9004},
    {"null": False, "utype": 1, "has_path": True, "stat_x": 0, "stat_y": 0, "dyn_x": 500, "dyn_y": 600, "spawned": 0},
    {"null": False, "utype": 3, "has_path": False, "stat_x": 0, "stat_y": 0, "dyn_x": 0, "dyn_y": 0, "spawned": 0x9008},
]


def make_case(rng):
    utype = rng.choice([0, 1, 2, 3, 4, 5, 6])
    has_path = True if utype in (2, 4, 5) else rng.choice([True, False])
    return {
        "null": rng.choice([False, False, False, True]),
        "utype": utype,
        "has_path": has_path,
        "stat_x": rng.randrange(1 << 16),
        "stat_y": rng.randrange(1 << 16),
        "dyn_x": rng.randrange(1 << 16),
        "dyn_y": rng.randrange(1 << 16),
        "spawned": rng.choice([0, 0x8000, rng.randrange(0x1000, 0x20000, 4)]),
    }


def run_case(machine, case):
    unit = 0
    path = 0
    if not case["null"]:
        unit = machine.alloc(0x40)
        machine.w32(unit + 0, case["utype"])
        if case["has_path"]:
            path = machine.alloc(0x20)
            machine.w32(path + 0xC, case["stat_x"])
            machine.w32(path + 0x10, case["stat_y"])
            machine.w32(unit + 0x2C, path)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["dyn_x"], case["dyn_y"], case["spawned"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["dyn_x"], case["dyn_y"], case["spawned"])
    machine.call(FUNC, ecx=unit, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return unit, path, rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x46B3C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        unit, path, got = run_case(machine, case)
        want = predict(case, unit, path)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                unit, path, got = run_case(machine, case)
                if got != mutated_predict(name, case, unit, path):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
