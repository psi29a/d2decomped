# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f6670 (renderer_perspective_centre) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_perspective_centre.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f6670

FUN_004f6670 (0x004f6670..0x004f66d4, 101 bytes) is stdcall(x, y) with ret 8.
It asserts line 0x61 unless renderer mode [0x7c8cb0] is in {4, 5, 6, 7}, and
asserts line 0x62 unless perspective flag [0x72da48] is non-zero. Otherwise it
stores x into [0x7c977c] and y into [0x7c9778], invokes vtable slot +0x60 of
[0x7c8cc0] with (ecx=x, edx=y), and returns its EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F6670
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
G_MODE = 0x007C8CB0
G_PERSP = 0x0072DA48
G_VTABLE = 0x007C8CC0
G_CENTRE_X = 0x007C977C
G_CENTRE_Y = 0x007C9778
LIMIT = 2000


class Rig:
    def __init__(self, machine):
        self.assert_line = None
        self.slot_calls = []
        self.slot_ret = 0
        machine.hook(ASSERT_CALLER, self._on_assert_caller, 0)
        machine.hook(ASSERT_LOG, lambda e: 0, 0)
        machine.hook(EXIT_FN, self._on_exit, 0)
        self.slot_stub = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[self.slot_stub] = ("slot_60", self._on_slot)

    def reset(self, slot_ret):
        self.assert_line = None
        self.slot_calls = []
        self.slot_ret = slot_ret

    def _on_assert_caller(self, e):
        self.assert_line = e.arg(0)
        return 0xDEAD0001

    def _on_exit(self, e):
        e.mu.emu_stop()
        return 0

    def _on_slot(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.slot_calls.append((ecx, edx, e.r32(G_CENTRE_X), e.r32(G_CENTRE_Y)))
        return self.slot_ret, 0


def run_case(machine, rig, case):
    rig.reset(case["slot_ret"])
    vtable = machine.alloc(0x80)
    machine.w32(vtable + 0x60, rig.slot_stub)
    machine.w32(G_MODE, case["mode"])
    machine.w32(G_PERSP, case["persp"])
    machine.w32(G_VTABLE, vtable)
    machine.w32(G_CENTRE_X, 0xAAAAAAAA)
    machine.w32(G_CENTRE_Y, 0xBBBBBBBB)
    eax = machine.call(FUNC, case["x"], case["y"], limit=LIMIT, require_return=False)
    return {
        "assert_line": rig.assert_line,
        "slot_calls": rig.slot_calls,
        "gx": machine.r32(G_CENTRE_X),
        "gy": machine.r32(G_CENTRE_Y),
        "ret": eax if rig.assert_line is None else None,
    }


def predict(case):
    if case["mode"] not in (4, 5, 6, 7):
        return {"assert_line": 0x61, "slot_calls": [], "gx": 0xAAAAAAAA, "gy": 0xBBBBBBBB, "ret": None}
    if case["persp"] == 0:
        return {"assert_line": 0x62, "slot_calls": [], "gx": 0xAAAAAAAA, "gy": 0xBBBBBBBB, "ret": None}
    return {
        "assert_line": None,
        "slot_calls": [(case["x"], case["y"], case["x"], case["y"])],
        "gx": case["x"],
        "gy": case["y"],
        "ret": case["slot_ret"],
    }


def mutated_predict(name, case):
    valid_modes = (3, 4, 5, 6, 7) if name == "allow_mode_3" else (4, 5, 7) if name == "reject_mode_6" else (4, 5, 6, 7)
    if case["mode"] not in valid_modes:
        return {"assert_line": 0x61, "slot_calls": [], "gx": 0xAAAAAAAA, "gy": 0xBBBBBBBB, "ret": None}
    if name != "skip_persp_assert" and case["persp"] == 0:
        return {"assert_line": 0x62, "slot_calls": [], "gx": 0xAAAAAAAA, "gy": 0xBBBBBBBB, "ret": None}
    gx, gy = (case["y"], case["x"]) if name == "swap_xy_globals" else (case["x"], case["y"])
    ret = (case["slot_ret"] ^ 1) if name == "wrong_return" else case["slot_ret"]
    calls = [] if name == "skip_slot_call" else [(case["x"], case["y"], gx, gy)]
    return {"assert_line": None, "slot_calls": calls, "gx": gx, "gy": gy, "ret": ret}


MUTATIONS = {
    "allow_mode_3": "mode 3 allowed without assert 0x61",
    "reject_mode_6": "mode 6 rejected with assert 0x61",
    "skip_persp_assert": "perspective == 0 does not assert 0x62",
    "swap_xy_globals": "x and y stored into swapped globals 0x7c977c/0x7c9778",
    "skip_slot_call": "vtable +0x60 slot is not invoked",
    "wrong_return": "slot return value not forwarded",
}

FIXED_CASES = [
    {"mode": 3, "persp": 1, "x": 100, "y": 200, "slot_ret": 1},
    {"mode": 4, "persp": 0, "x": 100, "y": 200, "slot_ret": 1},
    {"mode": 4, "persp": 1, "x": 320, "y": 240, "slot_ret": 0x42},
    {"mode": 5, "persp": 1, "x": 400, "y": 300, "slot_ret": 0},
    {"mode": 6, "persp": 1, "x": 10, "y": 20, "slot_ret": 7},
    {"mode": 7, "persp": 1, "x": 0x1234, "y": 0x5678, "slot_ret": 9},
]


def make_case(rng):
    return {
        "mode": rng.choice([0, 3, 4, 5, 6, 7, 8]),
        "persp": rng.choice([0, 1, 2]),
        "x": rng.randrange(1 << 32),
        "y": rng.randrange(1 << 32),
        "slot_ret": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=469)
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
    print(f"PASS: renderer_perspective_centre ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
