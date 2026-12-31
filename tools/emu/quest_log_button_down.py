# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a2a20 (quest_log_button_down) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_log_button_down.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a2a20

FUN_004a2a20 (0x004a2a20..0x004a2a7c, 93 bytes) is the Quest Log button
pressed: one stack argument (ret 4), the click message (x word +0xc, y word
+0xe). It asks FUN_004a2970(x, y). When that returns nonzero AL, it sets
DAT_007bf2b0 to 1, calls FUN_004b9a00(ECX 4, EDX 0, 0, 0, 0), sets the
message's +0x18 to 1 and +0x1c to 0 and calls FUN_00420290(message).
Otherwise it sets DAT_007bf2b0 to 0 and the message's +0x18 to 0. The callees
are stubbed and recorded.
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

FUNC = 0x004A2A20
BUTTON_HIT = 0x004A2970
PANEL_SOUND = 0x004B9A00
CLICK_DONE = 0x00420290
FLAG = 0x007BF2B0

STATE = {}
CALLS = []


def on_hit(e):
    CALLS.append(("hit", e.arg(0), e.arg(1)))
    return STATE["hit"]


def on_sound(e):
    CALLS.append(("sound", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1), e.arg(2), e.read(FLAG, 1)[0]))
    return 0


def on_done(e):
    msg = e.arg(0)
    CALLS.append(("done", msg, e.r32(msg + 0x18), e.r32(msg + 0x1C)))
    return 0


def setup(machine):
    machine.hook(BUTTON_HIT, on_hit, 2)
    machine.hook(PANEL_SOUND, on_sound, 3)
    machine.hook(CLICK_DONE, on_done, 1)


def run_case(machine, case):
    CALLS.clear()
    msg = machine.alloc(0x20)
    machine.mu.mem_write(msg + 0x0C, (case["x"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(msg + 0x0E, (case["y"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(msg + 0x18, 0x77)
    machine.w32(msg + 0x1C, 0x66)
    machine.mu.mem_write(FLAG, bytes([0x55]))
    STATE["hit"] = case["hit"]
    machine.call(FUNC, msg, limit=LIMIT, require_return=True)
    case["_msg"] = msg
    return (machine.read(FLAG, 1)[0], machine.r32(msg + 0x18), machine.r32(msg + 0x1C)), list(CALLS)


def model(case, msg, al_only=True):
    calls = [("hit", case["x"], case["y"])]
    hit = (case["hit"] & 0xFF) if al_only else case["hit"]
    if hit:
        calls.append(("sound", 4, 0, 0, 0, 0, 1))
        calls.append(("done", msg, 1, 0))
        return (1, 1, 0), calls
    return (0, 0, 0x66), calls


def predict(case):
    return model(case, case["_msg"])


def mutated_predict(name, case):
    msg = case["_msg"]
    if name == "eax_tested":
        return model(case, msg, al_only=False)
    if name == "coords_swapped":
        return model(dict(case, x=case["y"], y=case["x"]), msg)
    if name == "miss_clears_1c":
        after, calls = model(case, msg)
        if not (case["hit"] & 0xFF):
            after = (0, 0, 0)
        return after, calls
    if name == "hit_flag_0":
        after, calls = model(case, msg)
        if case["hit"] & 0xFF:
            after = (0, 1, 0)
        return after, calls
    raise ValueError(name)


MUTATIONS = {
    "eax_tested": "the whole EAX of FUN_004a2970 tested instead of AL",
    "coords_swapped": "x and y passed swapped",
    "miss_clears_1c": "a miss also clears +0x1c",
    "hit_flag_0": "a hit leaves DAT_007bf2b0 at 0",
}

FIXED_CASES = [
    {"x": 10, "y": 20, "hit": 1},
    {"x": 10, "y": 20, "hit": 0},
    {"x": 0xFFFF, "y": 1, "hit": 0x100},
    {"x": 5, "y": 6, "hit": 0x1FF},
    {"x": 7, "y": 7, "hit": 0xFFFFFFFF},
]


def make_case(rng):
    return {"x": rng.randrange(1 << 16), "y": rng.randrange(1 << 16),
            "hit": rng.choice([0, 1, 0x100, 0x101, 0xFF])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=616)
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
    print(f"PASS: quest_log_button_down ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
