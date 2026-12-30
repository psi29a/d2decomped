# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00464420 (unit_repath_to_client_player) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_repath_to_client_player.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00464420

FUN_00464420 takes a unit in ECX (plain RET). Assuming [unit+0x2c] is non-null
(null hits assert id 0x7f3), it calls FUN_00624690(unit, 1), resolves the
coordinates of the client control unit DAT_007a6a70 (static offsets +0xc/+0x10
for unit types 2, 4, 5; otherwise path_get_y/path_get_x when [client+0x2c] is
non-null, else 0), and calls FUN_00649ef0(unit_path, x, y, 0).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x464420
FLAG_FN = 0x624690
PATH_GET_Y = 0x648900
PATH_GET_X = 0x6488C0
REPATH_FN = 0x649EF0
DAT_CLIENT = 0x7A6A70
LIMIT = 1500


class Rig:
    def __init__(self, machine, dyn_x, dyn_y):
        self.reset(dyn_x, dyn_y)
        machine.hook(FLAG_FN, self.on_flag, 2)
        machine.hook(PATH_GET_Y, self.on_y, 1)
        machine.hook(PATH_GET_X, self.on_x, 1)
        machine.hook(REPATH_FN, self.on_repath, 4)

    def reset(self, dyn_x, dyn_y):
        self.dyn_x = dyn_x
        self.dyn_y = dyn_y
        self.log = []

    def on_flag(self, e):
        self.log.append(("flag", e.arg(0), e.arg(1)))
        return 0

    def on_y(self, e):
        self.log.append(("y", e.arg(0)))
        return self.dyn_y

    def on_x(self, e):
        self.log.append(("x", e.arg(0)))
        return self.dyn_x

    def on_repath(self, e):
        self.log.append(("repath", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0


def predict(case, unit, upath, cpath):
    log = [("flag", unit, 1)]
    if case["ctype"] in (2, 4, 5):
        x, y = case["sx"], case["sy"]
    elif cpath != 0:
        log.append(("y", cpath))
        log.append(("x", cpath))
        x, y = case["dx"], case["dy"]
    else:
        x, y = 0, 0
    log.append(("repath", upath, x, y, 0))
    return log


MUTATIONS = {
    "flag_arg_zero": "calls FUN_00624690 with 0 instead of 1",
    "xy_swapped": "swaps x and y in FUN_00649ef0",
    "type_5_dynamic": "unit type 5 uses dynamic path getters",
    "null_cpath_calls_y": "calls path_get_y even when client path is 0",
    "repath_last_arg_one": "passes 1 instead of 0 as the last arg to FUN_00649ef0",
}


def mutated_predict(name, case, unit, upath, cpath):
    log = [("flag", unit, 0 if name == "flag_arg_zero" else 1)]
    stypes = (2, 4) if name == "type_5_dynamic" else (2, 4, 5)
    if case["ctype"] in stypes:
        x, y = case["sx"], case["sy"]
    elif cpath != 0 or name == "null_cpath_calls_y":
        log.append(("y", cpath))
        log.append(("x", cpath))
        x, y = case["dx"], case["dy"]
    else:
        x, y = 0, 0
    if name == "xy_swapped":
        x, y = y, x
    log.append(("repath", upath, x, y, 1 if name == "repath_last_arg_one" else 0))
    return log


FIXED_CASES = [
    {"ctype": 2, "has_cpath": True, "sx": 100, "sy": 200, "dx": 1, "dy": 2},
    {"ctype": 5, "has_cpath": True, "sx": 300, "sy": 400, "dx": 1, "dy": 2},
    {"ctype": 0, "has_cpath": True, "sx": 0, "sy": 0, "dx": 500, "dy": 600},
    {"ctype": 1, "has_cpath": False, "sx": 0, "sy": 0, "dx": 0, "dy": 0},
]


def make_case(rng):
    ctype = rng.choice([0, 1, 2, 3, 4, 5, 6])
    return {
        "ctype": ctype,
        "has_cpath": True if ctype in (2, 4, 5) else rng.choice([True, False]),
        "sx": rng.randrange(1, 10000),
        "sy": rng.randrange(1, 10000),
        "dx": rng.randrange(1, 10000),
        "dy": rng.randrange(1, 10000),
    }


def run_case(machine, case):
    unit = machine.alloc(0x40)
    upath = machine.alloc(0x20)
    machine.w32(unit + 0x2C, upath)
    client = machine.alloc(0x40)
    machine.w32(client + 0, case["ctype"])
    cpath = 0
    if case["has_cpath"]:
        cpath = machine.alloc(0x20)
        machine.w32(cpath + 0xC, case["sx"])
        machine.w32(cpath + 0x10, case["sy"])
        machine.w32(client + 0x2C, cpath)
    machine.w32(DAT_CLIENT, client)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["dx"], case["dy"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["dx"], case["dy"])
    machine.call(FUNC, ecx=unit, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return unit, upath, cpath, rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x464420)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        unit, upath, cpath, got = run_case(machine, case)
        want = predict(case, unit, upath, cpath)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                unit, upath, cpath, got = run_case(machine, case)
                if got != mutated_predict(name, case, unit, upath, cpath):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
