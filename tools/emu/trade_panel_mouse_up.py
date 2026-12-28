# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00489580 (trade_panel_mouse_up) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python trade_panel_mouse_up.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00489580

FUN_00489580 (0x00489580..0x0048976e, 495 bytes) is stdcall(msg) with ret 4.
When [0x7bcbf0] != 0xb, it clears [0x7bce9c] and returns. Otherwise it records
mouse (x, y) from u16[msg+0xc]/u16[msg+0xe], clears [0x7bce90]/[0x7bce94], and
dispatches across the trade panel regions: early hit via FUN_00486e10 (calling
FUN_004b8cb0), main rect [0x7bca34..0x7bca40], button rect A (FUN_00489430,
calling FUN_004b9070), button rect B (FUN_00489480, calling FUN_004b8cb0),
FUN_00498dc0 == 1 reset, and the drag-release / cancel paths updating globals
0x7bce18/1c/20/24/9c and completing the message via FUN_00420290.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00489580
PLAYER_FN = 0x00463DD0
MSG_STATE_FN = 0x00498DC0
INV_CHECK_FN = 0x0063C1E0
EARLY_HIT_FN = 0x00486E10
CB_B8CB0 = 0x004B8CB0
RECT_A_FN = 0x00489430
RECT_B_FN = 0x00489480
CB_B9070 = 0x004B9070
FALLBACK_CHK_FN = 0x00486DA0
ACTION_FN = 0x00454150
MSG_DONE_FN = 0x00420290
CB_B90B0 = 0x004B90B0

G_MODE = 0x007BCBF0
G_X = 0x007BCA4C
G_Y = 0x007BCBD8
G_R0 = 0x007BCE90
G_R1 = 0x007BCE94
G_XMIN = 0x007BCA34
G_XMAX = 0x007BCA38
G_YMIN = 0x007BCA3C
G_YMAX = 0x007BCA40
G_18 = 0x007BCE18
G_1C = 0x007BCE1C
G_20 = 0x007BCE20
G_24 = 0x007BCE24
G_2C = 0x007BCE2C
G_9C = 0x007BCE9C
LIMIT = 15000


class Rig:
    def __init__(self, machine):
        self.case = None
        self.player_ptr = 0
        self.events = []
        machine.hook(PLAYER_FN, lambda e: self.player_ptr, 0)
        machine.hook(MSG_STATE_FN, lambda e: self.case["msg_state"], 0)
        machine.hook(INV_CHECK_FN, lambda e: self.case["inv_chk"], 1)
        machine.hook(EARLY_HIT_FN, lambda e: self.case["early_hit"], 0)
        machine.hook(CB_B8CB0, self._make_ev("b8cb0"), 0)
        machine.hook(RECT_A_FN, lambda e: self.case["rect_a"], 0)
        machine.hook(RECT_B_FN, lambda e: self.case["rect_b"], 0)
        machine.hook(CB_B9070, self._on_b9070, 0)
        machine.hook(FALLBACK_CHK_FN, lambda e: self.case["fb_chk"], 0)
        machine.hook(ACTION_FN, self._on_action, 0)
        machine.hook(MSG_DONE_FN, self._on_done, 1)
        machine.hook(CB_B90B0, self._make_ev("b90b0"), 0)

    def reset(self, case, player_ptr):
        self.case = case
        self.player_ptr = player_ptr
        self.events = []

    def _make_ev(self, tag):
        def _fn(e):
            self.events.append((tag,))
            return 0
        return _fn

    def _on_b9070(self, e):
        self.events.append(("b9070", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _on_action(self, e):
        self.events.append(("action", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def _on_done(self, e):
        self.events.append(("done", e.arg(0)))
        return 0


def run_case(machine, rig, case):
    player = machine.alloc(0x80)
    machine.w32(player + 0x60, 0x3333)
    msg = machine.alloc(0x28)
    machine.mu.mem_write(msg + 0xC, struct.pack("<HH", case["x"], case["y"]))
    machine.w32(msg + 0x18, 0)
    machine.w32(msg + 0x1C, 99)

    machine.w32(G_MODE, case["mode"])
    machine.w32(G_XMIN, case["xmin"])
    machine.w32(G_XMAX, case["xmax"])
    machine.w32(G_YMIN, case["ymin"])
    machine.w32(G_YMAX, case["ymax"])
    machine.w32(G_18, case["g18"])
    machine.w32(G_1C, case["g1c"])
    machine.w32(G_20, case["g20"])
    machine.w32(G_24, case["g24"])
    machine.w32(G_2C, case["g2c"])
    machine.w32(G_9C, case["g9c"])
    machine.w32(G_R0, 7)
    machine.w32(G_R1, 8)

    rig.reset(case, player)
    machine.call(FUNC, msg, limit=LIMIT, require_return=True)
    return {
        "events": rig.events,
        "g": (
            machine.r32(G_18),
            machine.r32(G_1C),
            machine.r32(G_20),
            machine.r32(G_24),
            machine.r32(G_9C),
        ),
        "msg_flags": (machine.r32(msg + 0x18), machine.r32(msg + 0x1C)),
        "msg": msg,
    }


def predict(case, msg):
    g18, g1c, g20, g24, g9c = case["g18"], case["g1c"], case["g20"], case["g24"], case["g9c"]
    events = []
    if case["mode"] != 0xB:
        return events, (g18, g1c, g20, g24, 0), (0, 99)
    if case["msg_state"] == 0 and case["inv_chk"] == 0 and case["early_hit"] != 0:
        events.append(("b8cb0",))
        return events, (g18, g1c, g20, g24, g9c), (0, 99)
    in_main = case["xmin"] < case["x"] < case["xmax"] and case["ymin"] <= case["y"] <= case["ymax"]
    if in_main:
        events.append(("done", msg))
        if g18 != 0:
            events.append(("b90b0",))
        return events, (0, 0, g20, g24, 0), (1, 0)
    if case["rect_a"] != 0:
        if g18 != 0 and g20 != 0:
            events.append(("b9070", 0))
        events.append(("done", msg))
        return events, (g18, g1c, 0, g24, 0), (1, 0)
    if case["rect_b"] != 0:
        if g1c != 0 and g24 != 0:
            events.append(("b8cb0",))
            g1c = 0
        events.append(("done", msg))
        return events, (g18, g1c, g20, 0, 0), (1, 0)
    if case["msg_state"] == 1:
        return events, (0, 0, 0, g24, 0), (0, 99)
    if case["fb_chk"] != 0 and case["g2c"] == 0:
        events.append(("action", 2))
    if g9c == 0:
        events.append(("done", msg))
        if g18 != 0:
            events.append(("b90b0",))
        return events, (0, 0, g20, g24, 0), (1, 0)
    g9c = 0
    if g20 != 0:
        if g18 == 1:
            g18 = 0
            events.append(("b90b0",))
    elif g24 != 0 and g1c != 0:
        g1c = 0
    events.append(("done", msg))
    return events, (g18, g1c, 0, 0, 0), (1, 0)


def mutated_predict(name, case, msg):
    events, g, mf = predict(case, msg)
    if name == "mode_not_cleared" and case["mode"] != 0xB:
        return events, (g[0], g[1], g[2], g[3], case["g9c"]), mf
    if name == "skip_early_hit" and case["mode"] == 0xB and case["msg_state"] == 0 and case["inv_chk"] == 0 and case["early_hit"] != 0:
        return [], g, mf
    if name == "skip_rect_a_cb" and any(ev[0] == "b9070" for ev in events):
        return [ev for ev in events if ev[0] != "b9070"], g, mf
    if name == "skip_rect_b_cb" and case["rect_b"] != 0 and any(ev[0] == "b8cb0" for ev in events):
        return [ev for ev in events if ev[0] != "b8cb0"], g, mf
    if name == "skip_action" and any(ev[0] == "action" for ev in events):
        return [ev for ev in events if ev[0] != "action"], g, mf
    if name == "keep_g20_on_done" and mf == (1, 0) and case["g20"] != 0:
        return events, (g[0], g[1], case["g20"], g[3], g[4]), mf
    return events, g, mf


MUTATIONS = {
    "mode_not_cleared": "does not clear [0x7bce9c] when mode != 0xb",
    "skip_early_hit": "skips early FUN_004b8cb0 call",
    "skip_rect_a_cb": "skips FUN_004b9070 in rect A branch",
    "skip_rect_b_cb": "skips FUN_004b8cb0 in rect B branch",
    "skip_action": "skips FUN_00454150(2) fallback action",
    "keep_g20_on_done": "does not clear [0x7bce20] on rect A / release completion",
}


def base_case(**kw):
    c = {
        "mode": 0xB, "x": 10, "y": 10, "xmin": 100, "xmax": 200, "ymin": 100, "ymax": 200,
        "msg_state": 0, "inv_chk": 1, "early_hit": 0, "rect_a": 0, "rect_b": 0, "fb_chk": 0,
        "g18": 1, "g1c": 1, "g20": 1, "g24": 1, "g2c": 0, "g9c": 1,
    }
    c.update(kw)
    return c


FIXED_CASES = [
    base_case(mode=5, g9c=1),
    base_case(msg_state=0, inv_chk=0, early_hit=1),
    base_case(x=150, y=150, g18=1),
    base_case(rect_a=1, g18=1, g20=1),
    base_case(rect_b=1, g1c=1, g24=1),
    base_case(msg_state=1),
    base_case(fb_chk=1, g2c=0, g9c=1, g20=1, g18=1),
    base_case(fb_chk=0, g9c=1, g20=0, g24=1, g1c=1),
    base_case(fb_chk=0, g9c=0, g18=1),
]


def make_case(rng):
    return base_case(
        mode=rng.choice([0xB, 0xB, 0xB, 0]),
        x=rng.choice([10, 100, 150, 200]),
        y=rng.choice([10, 100, 150, 200]),
        msg_state=rng.choice([0, 1, 2]),
        inv_chk=rng.choice([0, 1]),
        early_hit=rng.choice([0, 1]),
        rect_a=rng.choice([0, 1]),
        rect_b=rng.choice([0, 1]),
        fb_chk=rng.choice([0, 1]),
        g18=rng.choice([0, 1, 2]),
        g1c=rng.choice([0, 1]),
        g20=rng.choice([0, 1]),
        g24=rng.choice([0, 1]),
        g2c=rng.choice([0, 1]),
        g9c=rng.choice([0, 1]),
    )


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=35)
    ap.add_argument("--seed", type=int, default=480)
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
        got = run_case(machine, rig, case)
        actual = (got["events"], got["g"], got["msg_flags"])
        exp = predict(case, got["msg"])
        actuals.append((case, got["msg"], actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c, m) != a for c, m, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: trade_panel_mouse_up ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
