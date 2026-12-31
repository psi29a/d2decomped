# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a4110 (quest_log_button_up) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_log_button_up.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a4110

FUN_004a4110 (0x004a4110..0x004a4172, 99 bytes) is the quest log button
let go, one stack argument the message (ret 4). It tests the mouse words at
message +0xc and +0xe with FUN_004a2970. When that hits and the pressed byte
DAT_007bf2b0 is set, it plays the sound FUN_00455f20(0) with ECX 0x11 and
EDX 1, opens the log with FUN_004a3fe0(ECX 0), clears the pressed byte, sets
message +0x18 to 1 and +0x1c to 0 and calls FUN_00420290(message). Otherwise
it clears the pressed byte and sets message +0x18 to 0. The callees are
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004A4110
BUTTON_HIT = 0x004A2970
PLAY_SOUND = 0x00455F20
OPEN_LOG = 0x004A3FE0
MESSAGE_DONE = 0x00420290
PRESSED = 0x007BF2B0

STATE = {}
CALLS = []


def on_hit(e):
    CALLS.append(("hit", e.arg(0), e.arg(1)))
    return STATE["hit"]


def on_sound(e):
    CALLS.append(("sound", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
    return 0


def on_open(e):
    CALLS.append(("open", e.mu.reg_read(UC_X86_REG_ECX)))
    return 0


def on_done(e):
    CALLS.append(("done", e.arg(0)))
    return 0


def setup(machine):
    machine.hook(BUTTON_HIT, on_hit, 2)
    machine.hook(PLAY_SOUND, on_sound, 1)
    machine.hook(OPEN_LOG, on_open, 0)
    machine.hook(MESSAGE_DONE, on_done, 1)


def run_case(machine, case):
    CALLS.clear()
    msg = machine.alloc(0x20)
    machine.mu.mem_write(msg + 0xC, (case["x"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(msg + 0xE, (case["y"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(msg + 0x18, case["m18"])
    machine.w32(msg + 0x1C, case["m1c"])
    machine.mu.mem_write(PRESSED, bytes([case["pressed"]]))
    STATE["hit"] = case["hit"]
    machine.call(FUNC, msg, limit=LIMIT, require_return=True)
    case["_msg"] = msg
    return (machine.read(PRESSED, 1)[0], machine.r32(msg + 0x18), machine.r32(msg + 0x1C), list(CALLS))


def model(case, sound_ecx=0x11):
    msg = case["_msg"]
    calls = [("hit", case["x"] & 0xFFFF, case["y"] & 0xFFFF)]
    if (case["hit"] & 0xFF) != 0 and case["pressed"] != 0:
        calls += [("sound", sound_ecx, 1, 0), ("open", 0), ("done", msg)]
        return 0, 1, 0, calls
    return 0, 0, case["m1c"], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "sound_10":
        return model(case, sound_ecx=0x10)
    if name == "hit_ignored":
        return model(dict(case, hit=1))
    if name == "pressed_ignored":
        return model(dict(case, pressed=1))
    if name == "fail_clears_1c":
        r = model(case)
        if not ((case["hit"] & 0xFF) != 0 and case["pressed"] != 0):
            return r[0], r[1], 0, r[3]
        return r
    raise ValueError(name)


MUTATIONS = {
    "sound_10": "sound 0x10 played",
    "hit_ignored": "button hit not required",
    "pressed_ignored": "pressed byte not required",
    "fail_clears_1c": "message +0x1c cleared on the other path",
}

FIXED_CASES = [
    {"x": 0x30, "y": 0x40, "hit": 1, "pressed": 1, "m18": 7, "m1c": 8},
    {"x": 0x30, "y": 0x40, "hit": 0, "pressed": 1, "m18": 7, "m1c": 8},
    {"x": 0x30, "y": 0x40, "hit": 1, "pressed": 0, "m18": 7, "m1c": 8},
    {"x": 0x1234, "y": 0x5678, "hit": 0x100, "pressed": 1, "m18": 7, "m1c": 8},
    {"x": 0xFFFF, "y": 1, "hit": 0xFF, "pressed": 2, "m18": 0, "m1c": 9},
]


def make_case(rng):
    return {"x": rng.randrange(1 << 16), "y": rng.randrange(1 << 16), "hit": rng.choice([0, 1, 1, 0x100]),
            "pressed": rng.choice([0, 1, 1, 2]), "m18": rng.randrange(1 << 32), "m1c": rng.randrange(1, 1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=630)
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
    print(f"PASS: quest_log_button_up ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
