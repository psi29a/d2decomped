# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00498340 (minipanel_hover_tip) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python minipanel_hover_tip.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00498340

FUN_00498340 (0x00498340..0x004983c9, 138 bytes) reads mouse (mx, my) from
FUN_00468730 / FUN_00468740 and screen size (w, h) from [0x71146c] / [0x711470].
When mx is in [trunc(w/2)-8, trunc(w/2)+5] and my is in [h-0x27, h-0xd], it
checks panel state FUN_004538d0(0x15), fetches string 0x1048 (if non-zero) or
0x1047 (if zero) via FUN_00524a30, and draws the tip via FUN_00502280 at
(x=trunc(w/2)-1, y=h-0x27, arg1=0, arg2=1).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00498340
MOUSE_X_FN = 0x00468730
MOUSE_Y_FN = 0x00468740
PANEL_OPEN_FN = 0x004538D0
STR_GET_FN = 0x00524A30
TIP_DRAW_FN = 0x00502280
G_WIDTH = 0x0071146C
G_HEIGHT = 0x00711470
FAKE_TIP_PTR = 0x12345000
LIMIT = 4000


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def trunc_div2(v):
    return int(v / 2)


class Rig:
    def __init__(self, machine):
        self.case = None
        self.panel_calls = []
        self.str_calls = []
        self.draw_calls = []
        machine.hook(MOUSE_X_FN, lambda e: self.case["mx"] & 0xFFFFFFFF, 0)
        machine.hook(MOUSE_Y_FN, lambda e: self.case["my"] & 0xFFFFFFFF, 0)
        machine.hook(PANEL_OPEN_FN, self._on_panel, 0)
        machine.hook(STR_GET_FN, self._on_str, 0)
        machine.hook(TIP_DRAW_FN, self._on_draw, 3)

    def reset(self, case):
        self.case = case
        self.panel_calls = []
        self.str_calls = []
        self.draw_calls = []

    def _on_panel(self, e):
        self.panel_calls.append(e.mu.reg_read(UC_X86_REG_ECX))
        return self.case["panel_open"]

    def _on_str(self, e):
        sid = e.mu.reg_read(UC_X86_REG_ECX)
        self.str_calls.append(sid)
        return FAKE_TIP_PTR + sid

    def _on_draw(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = s32(e.mu.reg_read(UC_X86_REG_EDX))
        self.draw_calls.append((ecx, edx, s32(e.arg(0)), e.arg(1), e.arg(2)))
        return 0


def run_case(machine, rig, case):
    rig.reset(case)
    machine.w32(G_WIDTH, case["w"] & 0xFFFFFFFF)
    machine.w32(G_HEIGHT, case["h"] & 0xFFFFFFFF)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return rig.panel_calls, rig.str_calls, rig.draw_calls


def predict(case):
    hw = trunc_div2(case["w"])
    if not (hw - 8 <= case["mx"] <= hw + 5 and case["h"] - 0x27 <= case["my"] <= case["h"] - 0xD):
        return [], [], []
    sid = 0x1048 if case["panel_open"] != 0 else 0x1047
    return [0x15], [sid], [(FAKE_TIP_PTR + sid, hw - 1, case["h"] - 0x27, 0, 1)]


def mutated_predict(name, case):
    hw = (case["w"] // 2) if name == "floor_div2" else trunc_div2(case["w"])
    lo_x = hw - 7 if name == "strict_x_lo" else hw - 8
    hi_x = hw + 4 if name == "strict_x_hi" else hw + 5
    lo_y = case["h"] - 0x26 if name == "strict_y_lo" else case["h"] - 0x27
    hi_y = case["h"] - 0xE if name == "strict_y_hi" else case["h"] - 0xD
    if not (lo_x <= case["mx"] <= hi_x and lo_y <= case["my"] <= hi_y):
        return [], [], []
    if name == "swap_str_ids":
        sid = 0x1047 if case["panel_open"] != 0 else 0x1048
    else:
        sid = 0x1048 if case["panel_open"] != 0 else 0x1047
    x_pos = hw if name == "x_no_minus1" else hw - 1
    return [0x15], [sid], [(FAKE_TIP_PTR + sid, x_pos, case["h"] - 0x27, 0, 1)]


MUTATIONS = {
    "floor_div2": "uses floor division w // 2 instead of C truncation toward zero",
    "strict_x_lo": "excludes mx == trunc(w/2) - 8",
    "strict_x_hi": "excludes mx == trunc(w/2) + 5",
    "strict_y_lo": "excludes my == h - 0x27",
    "strict_y_hi": "excludes my == h - 0x0d",
    "swap_str_ids": "swaps string ids 0x1047 and 0x1048",
    "x_no_minus1": "draws at trunc(w/2) instead of trunc(w/2) - 1",
}

FIXED_CASES = [
    {"w": 800, "h": 600, "mx": 392, "my": 600 - 0x27, "panel_open": 0},   # exact lo_x, lo_y
    {"w": 800, "h": 600, "mx": 405, "my": 600 - 0xD, "panel_open": 1},    # exact hi_x, hi_y
    {"w": 800, "h": 600, "mx": 391, "my": 600 - 0x15, "panel_open": 1},   # just outside lo_x
    {"w": 800, "h": 600, "mx": 406, "my": 600 - 0x15, "panel_open": 0},   # just outside hi_x
    {"w": 800, "h": 600, "mx": 400, "my": 600 - 0x28, "panel_open": 1},   # just outside lo_y
    {"w": 800, "h": 600, "mx": 400, "my": 600 - 0xC, "panel_open": 0},    # just outside hi_y
    {"w": -11, "h": 100, "mx": -13, "my": 100 - 0x15, "panel_open": 1},   # negative odd w: trunc=-5 vs floor=-6
]


def make_case(rng):
    w = rng.choice([640, 800, 1024, 801, -11, -3])
    h = rng.choice([480, 600, 768, 200])
    hw = trunc_div2(w)
    mx = hw + rng.randint(-12, 9)
    my = h + rng.randint(-0x2C, -0x8)
    return {"w": w, "h": h, "mx": mx, "my": my, "panel_open": rng.choice([0, 1, 2])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=472)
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
    print(f"PASS: minipanel_hover_tip ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
