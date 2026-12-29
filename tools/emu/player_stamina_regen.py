# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00580810 (player_stamina_regen) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python player_stamina_regen.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00580810

FUN_00580810 (0x00580810..0x00580857, 72 bytes) is fastcall with two stack
arguments (ret 8): ECX the game, EDX the player. It calls
FUN_005417d0(3, game +0xa8 + 1, arg0, arg1) with EDX the player, then
FUN_005541b0(player). When that returns 0 it calls FUN_00580610 with ESI
the player, and when that returns nonzero it calls FUN_00580500 and
FUN_005806f0. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00580810
REARM = 0x005417D0
CHECK_A = 0x005541B0
CHECK_B = 0x00580610
REGEN = 0x00580500
AFTER = 0x005806F0
LIMIT = 2000
M32 = 0xFFFFFFFF

STATE = {}
CALLS = []


def on_rearm(e):
    CALLS.append(("rearm", e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
    return 0


def on_check_a(e):
    CALLS.append(("check_a", e.mu.reg_read(UC_X86_REG_ECX)))
    return STATE["a"]


def on_check_b(e):
    CALLS.append(("check_b", e.mu.reg_read(UC_X86_REG_ESI)))
    return STATE["b"]


def on_regen(e):
    CALLS.append(("regen",))
    return 0


def on_after(e):
    CALLS.append(("after",))
    return 0


def run_case(machine, case):
    CALLS.clear()
    STATE["a"] = case["a"]
    STATE["b"] = case["b"]
    game = machine.alloc(0xC0)
    machine.w32(game + 0xA8, case["frame"])
    machine.call(FUNC, case["arg0"], case["arg1"], ecx=game, edx=case["player"],
                 limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, event=3, plus=1, skip_b=False):
    calls = [("rearm", case["player"], event, (case["frame"] + plus) & M32, case["arg0"], case["arg1"])]
    calls.append(("check_a", case["player"]))
    if case["a"] != 0:
        return calls
    if skip_b:
        return calls
    calls.append(("check_b", case["player"]))
    if case["b"] == 0:
        return calls
    calls.append(("regen",))
    calls.append(("after",))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "event_2":
        return model(case, event=2)
    if name == "frame_same":
        return model(case, plus=0)
    if name == "check_b_skipped":
        return model(case, skip_b=True)
    if name == "check_a_inverted":
        return model(dict(case, a=0 if case["a"] else 1))
    if name == "check_b_inverted":
        return model(dict(case, b=0 if case["b"] else 1))
    raise ValueError(name)


MUTATIONS = {
    "event_2": "event 2 re-armed instead of event 3",
    "frame_same": "the frame not incremented",
    "check_b_skipped": "FUN_00580610 not called",
    "check_a_inverted": "FUN_005541b0's nonzero result continues",
    "check_b_inverted": "FUN_00580610's zero result regenerates",
}

FIXED_CASES = [
    {"player": 0x1000, "frame": 10, "arg0": 1, "arg1": 2, "a": 0, "b": 1},
    {"player": 0x1000, "frame": 10, "arg0": 1, "arg1": 2, "a": 1, "b": 1},
    {"player": 0x1000, "frame": 10, "arg0": 1, "arg1": 2, "a": 0, "b": 0},
    {"player": 0x2000, "frame": M32, "arg0": 3, "arg1": 4, "a": 0, "b": 5},
]


def make_case(rng):
    return {"player": rng.randrange(1 << 32), "frame": rng.randrange(1 << 32),
            "arg0": rng.randrange(1 << 32), "arg1": rng.randrange(1 << 32),
            "a": rng.choice([0, 1]), "b": rng.choice([0, 1])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=576)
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
    machine.hook(REARM, on_rearm, 4)
    machine.hook(CHECK_A, on_check_a, 0)
    machine.hook(CHECK_B, on_check_b, 0)
    machine.hook(REGEN, on_regen, 0)
    machine.hook(AFTER, on_after, 0)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
        results.append(actual)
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
    print(f"PASS: player_stamina_regen ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
