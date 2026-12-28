# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a6260 (controls_leave_assign) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python controls_leave_assign.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a6260

FUN_004a6260 (0x004a6260..0x004a630b, 172 bytes) takes a key code in ECX.
It reads slot_val = [ [0x724264] + [0x7c02b0] * 10 ] and calls FUN_00469c20
with (ecx=slot_val, edx=[0x7246d4], stack=[key_code, &out_word]). If that
returns non-zero, it unregisters four control tables via window_handle_get
(FUN_004f59a0) and FUN_00451e10 ((0x724738, 6), (0x72478c, 1), (0x724780, 1),
(0x72472c, 1)), calls window_controls_set (FUN_00454980), and clears [0x7c02b8].
Otherwise, if out_word != 0, it stores out_word at word[0x7c02c4] and stores
GetTickCount() at [0x7c02c8].
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004A6260
ASSIGN_FN = 0x00469C20
HWND_GET_FN = 0x004F59A0
UNREG_FN = 0x00451E10
CONTROLS_SET_FN = 0x00454980
IAT_GET_TICK = 0x006CC260
G_CUR_SLOT = 0x007C02B0
G_TABLE_PTR = 0x00724264
G_ASSIGN_EDX = 0x007246D4
G_ACTIVE = 0x007C02B8
G_CONFLICT_KEY = 0x007C02C4
G_CONFLICT_TICK = 0x007C02C8
TABLES = ((0x00724738, 6), (0x0072478C, 1), (0x00724780, 1), (0x0072472C, 1))
LIMIT = 4000


class Rig:
    def __init__(self, machine):
        self.case = None
        self.assign_calls = []
        self.events = []
        self.hwnd_seq = 0
        machine.hook(ASSIGN_FN, self._on_assign, 2)
        machine.hook(HWND_GET_FN, self._on_hwnd, 0)
        machine.hook(UNREG_FN, self._on_unreg, 1)
        machine.hook(CONTROLS_SET_FN, self._on_set, 0)
        machine.slots[machine.r32(IAT_GET_TICK)] = ("GetTickCount", self._on_tick)

    def reset(self, case):
        self.case = case
        self.assign_calls = []
        self.events = []
        self.hwnd_seq = 0

    def _on_assign(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        key = e.arg(0)
        out_ptr = e.arg(1)
        e.w32(out_ptr, self.case["out_word"] & 0xFFFF)
        self.assign_calls.append((ecx, edx, key))
        return self.case["assign_ret"]

    def _on_hwnd(self, e):
        self.hwnd_seq += 1
        return 0x5000 + self.hwnd_seq

    def _on_unreg(self, e):
        hwnd = e.mu.reg_read(UC_X86_REG_ECX)
        tbl = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("unreg", hwnd, tbl, e.arg(0)))
        return 0

    def _on_set(self, e):
        self.events.append(("controls_set",))
        return 0

    def _on_tick(self, e):
        self.events.append(("GetTickCount",))
        return self.case["tick"], 0


def run_case(machine, rig, case):
    rig.reset(case)
    table = machine.alloc(16 * 10)
    machine.w32(table + case["slot_idx"] * 10, case["slot_val"])
    machine.w32(G_TABLE_PTR, table)
    machine.w32(G_CUR_SLOT, case["slot_idx"])
    machine.w32(G_ASSIGN_EDX, case["assign_edx"])
    machine.w32(G_ACTIVE, 1)
    machine.w32(G_CONFLICT_KEY, 0xAAAA)
    machine.w32(G_CONFLICT_TICK, 0xBBBBBBBB)
    machine.call(FUNC, ecx=case["key_code"], limit=LIMIT, require_return=True)
    return {
        "assign": rig.assign_calls,
        "events": rig.events,
        "active": machine.r32(G_ACTIVE),
        "conflict_key": machine.r16(G_CONFLICT_KEY),
        "conflict_tick": machine.r32(G_CONFLICT_TICK),
    }


def predict(case):
    assign = [(case["slot_val"], case["assign_edx"], case["key_code"])]
    if case["assign_ret"] != 0:
        events = [("unreg", 0x5001 + i, tbl, arg) for i, (tbl, arg) in enumerate(TABLES)]
        events.append(("controls_set",))
        return {"assign": assign, "events": events, "active": 0, "conflict_key": 0xAAAA, "conflict_tick": 0xBBBBBBBB}
    if (case["out_word"] & 0xFFFF) != 0:
        return {
            "assign": assign,
            "events": [("GetTickCount",)],
            "active": 1,
            "conflict_key": case["out_word"] & 0xFFFF,
            "conflict_tick": case["tick"],
        }
    return {"assign": assign, "events": [], "active": 1, "conflict_key": 0xAAAA, "conflict_tick": 0xBBBBBBBB}


def mutated_predict(name, case):
    res = predict(case)
    if name == "skip_clear_active" and case["assign_ret"] != 0:
        res["active"] = 1
    elif name == "skip_controls_set" and case["assign_ret"] != 0:
        res["events"] = [ev for ev in res["events"] if ev[0] != "controls_set"]
    elif name == "wrong_first_unreg_arg" and case["assign_ret"] != 0:
        evs = list(res["events"])
        evs[0] = ("unreg", evs[0][1], evs[0][2], 1)
        res["events"] = evs
    elif name == "skip_conflict_tick" and case["assign_ret"] == 0 and (case["out_word"] & 0xFFFF) != 0:
        res["conflict_tick"] = 0xBBBBBBBB
    elif name == "write_zero_conflict" and case["assign_ret"] == 0 and (case["out_word"] & 0xFFFF) == 0:
        res["conflict_key"] = 0
        res["conflict_tick"] = case["tick"]
        res["events"] = [("GetTickCount",)]
    elif name == "wrong_stride" and case["slot_idx"] != 0:
        res["assign"] = [(0, case["assign_edx"], case["key_code"])]
    return res


MUTATIONS = {
    "skip_clear_active": "does not clear [0x7c02b8] on successful assign",
    "skip_controls_set": "skips window_controls_set call",
    "wrong_first_unreg_arg": "passes 1 instead of 6 to first FUN_00451e10 call",
    "skip_conflict_tick": "does not record GetTickCount on conflict",
    "write_zero_conflict": "records conflict even when out_word == 0",
    "wrong_stride": "uses wrong entry stride for [0x724264] + idx*10",
}

FIXED_CASES = [
    {"slot_idx": 3, "slot_val": 0x11223344, "assign_edx": 0x55, "key_code": 0x100, "assign_ret": 1, "out_word": 0, "tick": 999},
    {"slot_idx": 0, "slot_val": 0xAABBCCDD, "assign_edx": 0x66, "key_code": 0x101, "assign_ret": 0, "out_word": 0x1234, "tick": 0x5555},
    {"slot_idx": 2, "slot_val": 0x77889900, "assign_edx": 0x77, "key_code": 0x102, "assign_ret": 0, "out_word": 0, "tick": 0x7777},
]


def make_case(rng):
    return {
        "slot_idx": rng.randint(0, 12),
        "slot_val": rng.randrange(1 << 32),
        "assign_edx": rng.randrange(1 << 32),
        "key_code": rng.choice([0x100, 0x101, 0x102, rng.randint(0, 0x300)]),
        "assign_ret": rng.choice([0, 0, 1]),
        "out_word": rng.choice([0, 0, 1, 0x41, 0xFFFF]),
        "tick": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=476)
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
    print(f"PASS: controls_leave_assign ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
