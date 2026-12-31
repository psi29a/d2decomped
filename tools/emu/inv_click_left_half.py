# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a76c0 (inv_click_left_half) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inv_click_left_half.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a76c0

FUN_004a76c0 (0x004a76c0..0x004a771b, 92 bytes) is inv_click_left_half, ESI
the click message (x word +0xc, y word +0xe). It returns 0 unless the
resolution (FUN_004f5160) is 2 and FUN_00498dc0(ESI) is 0, x is at most
width / 2 (DAT_0071146c, signed, toward zero) and y is below height - 0x2f
(DAT_00711470). Then cursor state 6 (FUN_00468830) runs FUN_00453ec0, the
click is marked handled (+0x18 = 1), FUN_00420290(message) is called and it
returns 1. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004A76C0
RESOLUTION = 0x004F5160
BELT_SLOT = 0x00498DC0
CURSOR_STATE = 0x00468830
CURSOR_ACTION = 0x00453EC0
CLICK_DONE = 0x00420290
WIDTH = 0x0071146C
HEIGHT = 0x00711470

STATE = {}
CALLS = []


def on_resolution(e):
    CALLS.append(("resolution",))
    return STATE["res"]


def on_belt(e):
    CALLS.append(("belt", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["belt"]


def on_cursor(e):
    CALLS.append(("cursor",))
    return STATE["cursor"]


def on_action(e):
    CALLS.append(("action",))
    return 0


def on_done(e):
    msg = e.arg(0)
    CALLS.append(("done", msg, e.r32(msg + 0x18)))
    return 0


def setup(machine):
    machine.hook(RESOLUTION, on_resolution, 0)
    machine.hook(BELT_SLOT, on_belt, 0)
    machine.hook(CURSOR_STATE, on_cursor, 0)
    machine.hook(CURSOR_ACTION, on_action, 0)
    machine.hook(CLICK_DONE, on_done, 1)


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    CALLS.clear()
    msg = machine.alloc(0x20)
    machine.mu.mem_write(msg + 0x0C, (case["x"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(msg + 0x0E, (case["y"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(msg + 0x18, 0x77)
    machine.w32(WIDTH, case["w"])
    machine.w32(HEIGHT, case["h"])
    STATE["res"] = case["res"]
    STATE["belt"] = case["belt"]
    STATE["cursor"] = case["cursor"]
    eax = machine.call(FUNC, limit=LIMIT, require_return=True, regs={"esi": msg})
    run = (msg, eax, machine.r32(msg + 0x18), list(CALLS))
    case["_run"] = run
    return run[1], run[2], run[3]


def model(case, msg, res=2, top=-0x2F, inclusive=True, handled=1):
    calls = [("resolution",)]
    if case["res"] != res:
        return 0, 0x77, calls
    calls.append(("belt", msg))
    if case["belt"] != 0:
        return 0, 0x77, calls
    half = int(signed(case["w"]) / 2)
    if case["x"] > half if inclusive else case["x"] >= half:
        return 0, 0x77, calls
    if case["y"] >= signed(case["h"]) + top:
        return 0, 0x77, calls
    calls.append(("cursor",))
    if case["cursor"] == 6:
        calls.append(("action",))
    calls.append(("done", msg, handled))
    return 1, handled, calls


def predict(case):
    return model(case, case["_run"][0])


def mutated_predict(name, case):
    msg = case["_run"][0]
    if name == "resolution_1":
        return model(case, msg, res=1)
    if name == "top_2e":
        return model(case, msg, top=-0x2E)
    if name == "x_exclusive":
        return model(case, msg, inclusive=False)
    if name == "handled_2":
        return model(case, msg, handled=2)
    raise ValueError(name)


MUTATIONS = {
    "resolution_1": "resolution 1 accepted",
    "top_2e": "y bound height - 0x2e",
    "x_exclusive": "x equal to width / 2 rejected",
    "handled_2": "click marked handled with 2",
}

FIXED_CASES = [
    {"res": 2, "belt": 0, "cursor": 6, "x": 400, "y": 100, "w": 800, "h": 600},
    {"res": 2, "belt": 0, "cursor": 0, "x": 401, "y": 100, "w": 800, "h": 600},
    {"res": 2, "belt": 0, "cursor": 6, "x": 100, "y": 600 - 0x2F, "w": 800, "h": 600},
    {"res": 2, "belt": 0, "cursor": 6, "x": 100, "y": 600 - 0x30, "w": 800, "h": 600},
    {"res": 1, "belt": 0, "cursor": 6, "x": 100, "y": 100, "w": 800, "h": 600},
    {"res": 2, "belt": 1, "cursor": 6, "x": 100, "y": 100, "w": 800, "h": 600},
    {"res": 2, "belt": 0, "cursor": 5, "x": 0, "y": 0, "w": 801, "h": 600},
    {"res": 2, "belt": 0, "cursor": 6, "x": 0, "y": 0, "w": 0xFFFFFC00, "h": 0x20},
    {"res": 2, "belt": 0, "cursor": 6, "x": 0, "y": 0xFFFF, "w": 800, "h": 0x2E},
]


def make_case(rng):
    w = rng.choice([800, 801, 640, 0xFFFFFC00])
    h = rng.choice([600, 480, 0x2E, 0x30])
    return {"res": rng.choice([2, 2, 2, 1, 0]), "belt": rng.choice([0, 0, 0, 1]),
            "cursor": rng.choice([6, 6, 5, 0]),
            "x": rng.choice([0, w // 2, w // 2 + 1, rng.randrange(1000)]) & 0xFFFF,
            "y": rng.choice([0, h - 0x2F, h - 0x30, rng.randrange(700)]) & 0xFFFF,
            "w": w, "h": h}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=612)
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
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        case["_actual"] = actual
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: inv_click_left_half ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
