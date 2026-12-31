# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c04e0 (use_item_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python use_item_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c04e0

FUN_004c04e0 (0x004c04e0..0x004c0543, 100 bytes) is a release in the use
item panel, one stack argument the message (ret 4). It sets message +0x18 to
1 and +0x1c to 0 and calls FUN_00420290(message). In state 2
(DAT_007c5474) it returns when FUN_004c0450 (EBX and EDI the mouse words at
message +0xc and +0xe) is nonzero, and otherwise calls FUN_004c02f0 when
FUN_00489190(message) is nonzero. In other states it calls
FUN_004890b0(message) and, when that is 0, FUN_004c0450. The callees are
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004C04E0
MESSAGE_DONE = 0x00420290
BUTTON_UP = 0x004C0450
CLOSE_BOX = 0x00489190
CANCEL = 0x004C02F0
CLOSE_HELD = 0x004890B0
STATE_G = 0x007C5474

STATE = {}
CALLS = []


def on_done(e):
    CALLS.append(("done", e.arg(0), e.r32(e.arg(0) + 0x18), e.r32(e.arg(0) + 0x1C)))
    return 0


def on_button(e):
    CALLS.append(("button", e.mu.reg_read(UC_X86_REG_EBX), e.mu.reg_read(UC_X86_REG_EDI)))
    return STATE["button"]


def on_close(e):
    CALLS.append(("close", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["close"]


def on_cancel(e):
    CALLS.append(("cancel",))
    return 0


def on_held(e):
    CALLS.append(("held", e.arg(0)))
    return STATE["held"]


def setup(machine):
    machine.hook(MESSAGE_DONE, on_done, 1)
    machine.hook(BUTTON_UP, on_button, 0)
    machine.hook(CLOSE_BOX, on_close, 0)
    machine.hook(CANCEL, on_cancel, 0)
    machine.hook(CLOSE_HELD, on_held, 1)


def run_case(machine, case):
    CALLS.clear()
    msg = machine.alloc(0x20)
    machine.mu.mem_write(msg + 0xC, (case["x"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(msg + 0xE, (case["y"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(msg + 0x18, case["m18"])
    machine.w32(msg + 0x1C, case["m1c"])
    machine.w32(STATE_G, case["state"])
    for k in ("button", "close", "held"):
        STATE[k] = case[k]
    machine.call(FUNC, msg, limit=LIMIT, require_return=True)
    case["_msg"] = msg
    return machine.r32(msg + 0x18), machine.r32(msg + 0x1C), list(CALLS)


def model(case, st=2):
    msg = case["_msg"]
    calls = [("done", msg, 1, 0)]
    if case["state"] == st:
        calls.append(("button", case["x"] & 0xFFFF, case["y"] & 0xFFFF))
        if case["button"] == 0:
            calls.append(("close", msg))
            if case["close"] != 0:
                calls.append(("cancel",))
    else:
        calls.append(("held", msg))
        if case["held"] == 0:
            calls.append(("button", case["x"] & 0xFFFF, case["y"] & 0xFFFF))
    return 1, 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "state_3":
        return model(case, st=3)
    if name == "keeps_1c":
        r = model(case)
        return r[0], case["m1c"], r[2]
    if name == "close_inverted":
        return model(dict(case, close=0 if case["close"] != 0 else 1))
    if name == "xy_swapped":
        r = model(case)
        calls = [c if c[0] != "button" else ("button", c[2], c[1]) for c in r[2]]
        return r[0], r[1], calls
    raise ValueError(name)


MUTATIONS = {
    "state_3": "state 3 treated as state 2",
    "keeps_1c": "message +0x1c not cleared",
    "close_inverted": "FUN_00489190 result inverted",
    "xy_swapped": "mouse x and y swapped for FUN_004c0450",
}

FIXED_CASES = [
    {"x": 0x11, "y": 0x22, "m18": 5, "m1c": 6, "state": 2, "button": 0, "close": 1, "held": 0},
    {"x": 0x11, "y": 0x22, "m18": 5, "m1c": 6, "state": 2, "button": 1, "close": 1, "held": 0},
    {"x": 0x11, "y": 0x22, "m18": 5, "m1c": 6, "state": 2, "button": 0, "close": 0, "held": 0},
    {"x": 0x11, "y": 0x22, "m18": 5, "m1c": 6, "state": 3, "button": 0, "close": 1, "held": 0},
    {"x": 0x33, "y": 0x44, "m18": 5, "m1c": 6, "state": 1, "button": 0, "close": 1, "held": 1},
    {"x": 0x33, "y": 0x44, "m18": 5, "m1c": 0, "state": 0, "button": 0, "close": 1, "held": 0},
]


def make_case(rng):
    return {"x": rng.randrange(1 << 16), "y": rng.randrange(1 << 16), "m18": rng.randrange(1 << 32),
            "m1c": rng.randrange(1, 1 << 32), "state": rng.choice([0, 1, 2, 2, 3]),
            "button": rng.choice([0, 0, 1]), "close": rng.choice([0, 1]), "held": rng.choice([0, 0, 1])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=634)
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
    print(f"PASS: use_item_release ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
