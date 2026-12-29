# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00461b40 (click_skill_walk_in_range) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python click_skill_walk_in_range.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00461b40

FUN_00461b40 (0x00461b40..0x00461c65, 294 bytes) takes EAX=unit_id,
ECX=unit_type, EDX=click_rec. It asserts 0x52f if [click+8]==0 and 0x530 if
[click+4]==0. If [click]&0x20 is set or skill_target_in_range (FUN_00461ac0)
returns non-zero, it calls click_skill_send (FUN_00461700(1)) and returns 1.
Otherwise it queues pending_interact_set (FUN_00460780) with code 6 if bit 0
is set and 0xd if bit 1 is set, asserts 0x548 if dist-range <= 0 and 0x549 if
dist == 0, computes walk point p + trunc((t - p) * (dist - range) / dist),
calls FUN_00461840(eax=walk_y, ecx=walk_x, edi=player, stack=[[click+0x14]]),
and returns 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00461B40
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
CLICK_SEND_FN = 0x00461700
IN_RANGE_FN = 0x00461AC0
PENDING_SET_FN = 0x00460780
GET_X_FN = 0x0045ADF0
GET_Y_FN = 0x0045AE20
WALK_FN = 0x00461840
LIMIT = 10000


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def c_div(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


class Rig:
    def __init__(self, machine):
        self.case = None
        self.assert_line = None
        self.events = []
        machine.hook(ASSERT_CALLER, self._on_assert_caller, 0)
        machine.hook(ASSERT_LOG, lambda e: 0, 0)
        machine.hook(EXIT_FN, self._on_exit, 0)
        machine.hook(CLICK_SEND_FN, self._on_send, 1)
        machine.hook(IN_RANGE_FN, self._on_in_range, 2)
        machine.hook(PENDING_SET_FN, self._on_pending, 2)
        machine.hook(GET_X_FN, self._on_get_x, 0)
        machine.hook(GET_Y_FN, self._on_get_y, 0)
        machine.hook(WALK_FN, self._on_walk, 1)

    def reset(self, case):
        self.case = case
        self.assert_line = None
        self.events = []

    def _on_assert_caller(self, e):
        self.assert_line = e.arg(0)
        return 0xDEAD0001

    def _on_exit(self, e):
        e.mu.emu_stop()
        return 0

    def _on_send(self, e):
        self.events.append(("send", e.arg(0)))
        return 0

    def _on_in_range(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        range_ptr = e.arg(0)
        dist_ptr = e.arg(1)
        e.w32(range_ptr, self.case["range_out"] & 0xFFFFFFFF)
        e.w32(dist_ptr, self.case["dist_out"] & 0xFFFFFFFF)
        self.events.append(("in_range", ecx))
        return self.case["in_range_ret"]

    def _on_pending(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("pending", ecx, edx, e.arg(0), e.arg(1)))
        return 0

    def _on_get_x(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        return (self.case["px"] if unit == self.case["player"] else self.case["tx"]) & 0xFFFFFFFF

    def _on_get_y(self, e):
        unit = e.mu.reg_read(UC_X86_REG_ECX)
        return (self.case["py"] if unit == self.case["player"] else self.case["ty"]) & 0xFFFFFFFF

    def _on_walk(self, e):
        wy = s32(e.mu.reg_read(UC_X86_REG_EAX))
        wx = s32(e.mu.reg_read(UC_X86_REG_ECX))
        edi = e.mu.reg_read(UC_X86_REG_EDI)
        self.events.append(("walk", wx, wy, edi, e.arg(0)))
        return 0


def run_case(machine, rig, case):
    rig.reset(case)
    click = machine.alloc(0x28)
    machine.w32(click + 0x00, case["flags"])
    machine.w32(click + 0x04, case["player"])
    machine.w32(click + 0x08, case["target"])
    machine.w32(click + 0x14, case["walk_arg"])
    machine.w32(click + 0x1C, case["skill_ctx"])
    eax = machine.call(
        FUNC,
        ecx=case["unit_type"],
        edx=click,
        regs={"eax": case["unit_id"]},
        limit=LIMIT,
        require_return=False,
    )
    return rig.assert_line, rig.events, (eax if rig.assert_line is None else None)


def predict(case):
    if case["target"] == 0:
        return 0x52F, [], None
    if case["player"] == 0:
        return 0x530, [], None
    events = []
    if case["flags"] & 0x20:
        events.append(("send", 1))
        return None, events, 1
    events.append(("in_range", case["skill_ctx"]))
    if case["in_range_ret"] != 0:
        events.append(("send", 1))
        return None, events, 1
    if case["flags"] & 1:
        events.append(("pending", 6, case["player"], case["unit_type"], case["unit_id"]))
    if case["flags"] & 2:
        events.append(("pending", 0xD, case["player"], case["unit_type"], case["unit_id"]))
    delta = case["dist_out"] - case["range_out"]
    if delta <= 0:
        return 0x548, events, None
    if case["dist_out"] == 0:
        return 0x549, events, None
    wx = case["px"] + c_div((case["tx"] - case["px"]) * delta, case["dist_out"])
    wy = case["py"] + c_div((case["ty"] - case["py"]) * delta, case["dist_out"])
    events.append(("walk", wx, wy, case["player"], case["walk_arg"]))
    return None, events, 1


def mutated_predict(name, case):
    if case["target"] == 0:
        return (0x530 if name == "swap_null_asserts" else 0x52F), [], None
    if case["player"] == 0:
        return (0x52F if name == "swap_null_asserts" else 0x530), [], None
    events = []
    if (case["flags"] & 0x20) and name != "ignore_shift":
        events.append(("send", 1))
        return None, events, 1
    events.append(("in_range", case["skill_ctx"]))
    if case["in_range_ret"] != 0:
        events.append(("send", 1))
        return None, events, 1
    if (case["flags"] & 1) and name != "skip_pending_6":
        events.append(("pending", 6, case["player"], case["unit_type"], case["unit_id"]))
    if (case["flags"] & 2) and name != "skip_pending_d":
        events.append(("pending", 0xD, case["player"], case["unit_type"], case["unit_id"]))
    delta = case["dist_out"] - case["range_out"]
    if delta <= 0:
        return 0x548, events, None
    if case["dist_out"] == 0:
        return 0x549, events, None
    if name == "floor_div":
        wx = case["px"] + ((case["tx"] - case["px"]) * delta) // case["dist_out"]
        wy = case["py"] + ((case["ty"] - case["py"]) * delta) // case["dist_out"]
    elif name == "swap_walk_xy":
        wx = case["py"] + c_div((case["ty"] - case["py"]) * delta, case["dist_out"])
        wy = case["px"] + c_div((case["tx"] - case["px"]) * delta, case["dist_out"])
    else:
        wx = case["px"] + c_div((case["tx"] - case["px"]) * delta, case["dist_out"])
        wy = case["py"] + c_div((case["ty"] - case["py"]) * delta, case["dist_out"])
    events.append(("walk", wx, wy, case["player"], case["walk_arg"]))
    return None, events, 1


MUTATIONS = {
    "swap_null_asserts": "swaps 0x52f and 0x530 null pointer asserts",
    "ignore_shift": "shift bit 0x20 does not bypass range check",
    "skip_pending_6": "bit 0 does not queue pending_interact_set(6)",
    "skip_pending_d": "bit 1 does not queue pending_interact_set(0xd)",
    "floor_div": "uses floor division instead of signed C truncation toward zero",
    "swap_walk_xy": "swaps walk_x and walk_y passed to FUN_00461840",
}

FIXED_CASES = [
    {"flags": 0, "player": 0x100, "target": 0, "walk_arg": 1, "skill_ctx": 0x50, "unit_type": 1, "unit_id": 2,
     "in_range_ret": 0, "range_out": 2, "dist_out": 5, "px": 10, "py": 20, "tx": 30, "ty": 40},
    {"flags": 0, "player": 0, "target": 0x200, "walk_arg": 1, "skill_ctx": 0x50, "unit_type": 1, "unit_id": 2,
     "in_range_ret": 0, "range_out": 2, "dist_out": 5, "px": 10, "py": 20, "tx": 30, "ty": 40},
    {"flags": 0x20, "player": 0x100, "target": 0x200, "walk_arg": 1, "skill_ctx": 0x50, "unit_type": 1, "unit_id": 2,
     "in_range_ret": 0, "range_out": 2, "dist_out": 5, "px": 10, "py": 20, "tx": 30, "ty": 40},
    {"flags": 0, "player": 0x100, "target": 0x200, "walk_arg": 1, "skill_ctx": 0x51, "unit_type": 1, "unit_id": 2,
     "in_range_ret": 1, "range_out": 2, "dist_out": 5, "px": 10, "py": 20, "tx": 30, "ty": 40},
    {"flags": 3, "player": 0x100, "target": 0x200, "walk_arg": 9, "skill_ctx": 0x52, "unit_type": 4, "unit_id": 77,
     "in_range_ret": 0, "range_out": 3, "dist_out": 10, "px": 100, "py": 200, "tx": 93, "ty": 195},
    {"flags": 1, "player": 0x100, "target": 0x200, "walk_arg": 9, "skill_ctx": 0x53, "unit_type": 4, "unit_id": 77,
     "in_range_ret": 0, "range_out": 10, "dist_out": 10, "px": 0, "py": 0, "tx": 10, "ty": 10},
    {"flags": 2, "player": 0x100, "target": 0x200, "walk_arg": 9, "skill_ctx": 0x54, "unit_type": 4, "unit_id": 77,
     "in_range_ret": 0, "range_out": -5, "dist_out": 0, "px": 0, "py": 0, "tx": 10, "ty": 10},
]


def make_case(rng):
    return {
        "flags": rng.choice([0, 1, 2, 3, 0x20, 0x23]),
        "player": rng.choice([0, 0x100, 0x100, 0x100]),
        "target": rng.choice([0, 0x200, 0x200, 0x200]),
        "walk_arg": rng.randint(0, 100),
        "skill_ctx": rng.randint(1, 0xFFFF),
        "unit_type": rng.randint(0, 5),
        "unit_id": rng.randint(1, 1000),
        "in_range_ret": rng.choice([0, 0, 1]),
        "range_out": rng.randint(-5, 10),
        "dist_out": rng.randint(-2, 20),
        "px": rng.randint(-50, 50),
        "py": rng.randint(-50, 50),
        "tx": rng.randint(-50, 50),
        "ty": rng.randint(-50, 50),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=35)
    ap.add_argument("--seed", type=int, default=474)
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
    print(f"PASS: click_skill_walk_in_range ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
