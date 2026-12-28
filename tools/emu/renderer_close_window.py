# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f5900 (renderer_close_window) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python renderer_close_window.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f5900

FUN_004f5900 (0x004f5900..0x004f598b, 140 bytes) takes no arguments. It asserts
line 0x12c when driver vtable [0x7c8cc0] is null. When cursor-shown flag
[0x72db38] is 0, it calls ShowCursor(1) repeatedly until it returns >= 0 and
sets [0x72db38] = 1. It then calls vtable slot +0x10 (clearing ok=0 on zero
return), destroys [0x7c8cbc] via DestroyWindow if non-null (clearing ok=0 on
zero return and zeroing [0x7c8cbc]), calls ChangeDisplaySettingsA(0, 0), and
returns ok (1 or 0).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004F5900
ASSERT_CALLER = 0x00408090
ASSERT_LOG = 0x00408A60
EXIT_FN = 0x00681E09
IAT_SHOW_CURSOR = 0x006CC4D8
IAT_DESTROY_WINDOW = 0x006CC4E0
IAT_CHANGE_DISPLAY = 0x006CC4F4
G_VTABLE = 0x007C8CC0
G_CURSOR_SHOWN = 0x0072DB38
G_HWND = 0x007C8CBC
LIMIT = 4000


class Rig:
    def __init__(self, machine):
        self.assert_line = None
        self.events = []
        self.cursor_cnt = 0
        self.slot_ret = 0
        self.destroy_ret = 0
        machine.hook(ASSERT_CALLER, self._on_assert_caller, 0)
        machine.hook(ASSERT_LOG, lambda e: 0, 0)
        machine.hook(EXIT_FN, self._on_exit, 0)
        machine.slots[machine.r32(IAT_SHOW_CURSOR)] = ("ShowCursor", self._on_show_cursor)
        machine.slots[machine.r32(IAT_DESTROY_WINDOW)] = ("DestroyWindow", self._on_destroy)
        machine.slots[machine.r32(IAT_CHANGE_DISPLAY)] = ("ChangeDisplaySettingsA", self._on_change_disp)
        self.slot_stub = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[self.slot_stub] = ("slot_10", self._on_slot)

    def reset(self, case):
        self.assert_line = None
        self.events = []
        self.cursor_cnt = case["cursor_start"]
        self.slot_ret = case["slot_ret"]
        self.destroy_ret = case["destroy_ret"]

    def _on_assert_caller(self, e):
        self.assert_line = e.arg(0)
        return 0xDEAD0001

    def _on_exit(self, e):
        e.mu.emu_stop()
        return 0

    def _on_show_cursor(self, e):
        arg = e.arg(0)
        self.cursor_cnt += 1
        self.events.append(("ShowCursor", arg, self.cursor_cnt))
        return self.cursor_cnt & 0xFFFFFFFF, 1

    def _on_slot(self, e):
        self.events.append(("slot_10",))
        return self.slot_ret, 0

    def _on_destroy(self, e):
        hwnd = e.arg(0)
        self.events.append(("DestroyWindow", hwnd))
        return self.destroy_ret, 1

    def _on_change_disp(self, e):
        self.events.append(("ChangeDisplaySettingsA", e.arg(0), e.arg(1)))
        return 0, 2


def run_case(machine, rig, case):
    rig.reset(case)
    if case["null_vtable"]:
        machine.w32(G_VTABLE, 0)
    else:
        vtable = machine.alloc(0x40)
        machine.w32(vtable + 0x10, rig.slot_stub)
        machine.w32(G_VTABLE, vtable)
    machine.w32(G_CURSOR_SHOWN, case["cursor_shown"])
    machine.w32(G_HWND, case["hwnd"])
    eax = machine.call(FUNC, limit=LIMIT, require_return=False)
    return {
        "assert_line": rig.assert_line,
        "events": rig.events,
        "cursor_shown": machine.r32(G_CURSOR_SHOWN),
        "hwnd": machine.r32(G_HWND),
        "ret": eax if rig.assert_line is None else None,
    }


def predict(case):
    if case["null_vtable"]:
        return {
            "assert_line": 0x12C,
            "events": [],
            "cursor_shown": case["cursor_shown"],
            "hwnd": case["hwnd"],
            "ret": None,
        }
    events = []
    ok = 1
    cshown = case["cursor_shown"]
    if cshown == 0:
        cnt = case["cursor_start"]
        while True:
            cnt += 1
            events.append(("ShowCursor", 1, cnt))
            if cnt >= 0:
                break
        cshown = 1
    events.append(("slot_10",))
    if case["slot_ret"] == 0:
        ok = 0
    hwnd = case["hwnd"]
    if hwnd != 0:
        events.append(("DestroyWindow", hwnd))
        if case["destroy_ret"] == 0:
            ok = 0
        hwnd = 0
    events.append(("ChangeDisplaySettingsA", 0, 0))
    return {
        "assert_line": None,
        "events": events,
        "cursor_shown": cshown,
        "hwnd": hwnd,
        "ret": ok,
    }


def mutated_predict(name, case):
    if case["null_vtable"]:
        if name == "skip_null_vtable_assert":
            return {"assert_line": None, "events": [], "cursor_shown": case["cursor_shown"], "hwnd": case["hwnd"], "ret": 0}
        return predict(case)
    events = []
    ok = 1
    cshown = case["cursor_shown"]
    if cshown == 0 and name != "skip_showcursor_loop":
        cnt = case["cursor_start"]
        while True:
            cnt += 1
            events.append(("ShowCursor", 1, cnt))
            if cnt >= 0:
                break
        cshown = 1
    events.append(("slot_10",))
    if name != "ignore_slot10_zero" and case["slot_ret"] == 0:
        ok = 0
    hwnd = case["hwnd"]
    if hwnd != 0:
        events.append(("DestroyWindow", hwnd))
        if name != "ignore_destroy_zero" and case["destroy_ret"] == 0:
            ok = 0
        if name != "hwnd_not_cleared":
            hwnd = 0
    if name != "skip_change_display":
        events.append(("ChangeDisplaySettingsA", 0, 0))
    return {
        "assert_line": None,
        "events": events,
        "cursor_shown": cshown,
        "hwnd": hwnd,
        "ret": ok,
    }


MUTATIONS = {
    "skip_null_vtable_assert": "null vtable does not assert line 0x12c",
    "skip_showcursor_loop": "ShowCursor(1) loop skipped when cursor_shown == 0",
    "ignore_slot10_zero": "zero return from vtable +0x10 does not clear ok",
    "ignore_destroy_zero": "zero return from DestroyWindow does not clear ok",
    "hwnd_not_cleared": "0x7c8cbc is not cleared after DestroyWindow",
    "skip_change_display": "ChangeDisplaySettingsA(0, 0) is not called",
}

FIXED_CASES = [
    {"null_vtable": True, "cursor_shown": 0, "cursor_start": -1, "slot_ret": 1, "hwnd": 0x100, "destroy_ret": 1},
    {"null_vtable": False, "cursor_shown": 0, "cursor_start": -3, "slot_ret": 1, "hwnd": 0x200, "destroy_ret": 1},
    {"null_vtable": False, "cursor_shown": 1, "cursor_start": 0, "slot_ret": 0, "hwnd": 0x300, "destroy_ret": 1},
    {"null_vtable": False, "cursor_shown": 1, "cursor_start": 0, "slot_ret": 1, "hwnd": 0x400, "destroy_ret": 0},
    {"null_vtable": False, "cursor_shown": 1, "cursor_start": 0, "slot_ret": 1, "hwnd": 0, "destroy_ret": 0},
]


def make_case(rng):
    return {
        "null_vtable": rng.choice([False, False, False, True]),
        "cursor_shown": rng.choice([0, 1]),
        "cursor_start": rng.choice([-4, -2, -1, 0, 1]),
        "slot_ret": rng.choice([0, 1, 2]),
        "hwnd": rng.choice([0, 0x1000, 0xBEEF]),
        "destroy_ret": rng.choice([0, 1]),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=470)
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
    print(f"PASS: renderer_close_window ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
