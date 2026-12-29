# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00473c00 (weather_floor_splashes) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python weather_floor_splashes.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00473c00

FUN_00473c00 (0x00473c00..0x00473c32, 51 bytes) draws the rain splashes and
mud bubbles on the floor. It takes the splash pool pointer DAT_007a89fc and,
when the dword at pool +0x114 is not zero, calls FUN_00473a70 with ECX = that
pool and EDX = 0x7a89b0. It then takes the bubble pool pointer DAT_007a8a00
and, when the dword at pool +0x114 is not zero, tail-jumps to FUN_00473a70
with ECX = that pool and EDX = 0x7a893c. Otherwise it returns.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x00473C00
SPLASH_POOL = 0x007A89FC
BUBBLE_POOL = 0x007A8A00
SPLASH_CELS = 0x007A89B0
BUBBLE_CELS = 0x007A893C
DRAW = 0x00473A70
COUNT_OFF = 0x114


class Rig:
    def __init__(self, machine, splash, bubble):
        self.reset(splash, bubble)
        machine.hook(DRAW, self._on_draw, 0)

    def reset(self, splash, bubble):
        self.calls = []
        self.splash = splash
        self.bubble = bubble

    def _on_draw(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        who = "splash" if ecx == self.splash else "bubble" if ecx == self.bubble else ecx
        self.calls.append((who, e.mu.reg_read(UC_X86_REG_EDX)))


def run_case(machine, case):
    splash = machine.alloc(0x120)
    bubble = machine.alloc(0x120)
    machine.w32(splash + COUNT_OFF, case["splash"])
    machine.w32(bubble + COUNT_OFF, case["bubble"])
    machine.w32(SPLASH_POOL, splash)
    machine.w32(BUBBLE_POOL, bubble)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, splash, bubble)
        machine._oracle_rig = rig
    else:
        rig.reset(splash, bubble)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, splash_cels=SPLASH_CELS, bubble_cels=BUBBLE_CELS, swap=False):
    calls = []
    first = ("splash", case["splash"], splash_cels)
    second = ("bubble", case["bubble"], bubble_cels)
    if swap:
        first, second = second, first
    for who, count, cels in (first, second):
        if count != 0:
            calls.append((who, cels))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "swap_cels":
        return model(case, splash_cels=BUBBLE_CELS, bubble_cels=SPLASH_CELS)
    if name == "swap_pools":
        return model(case, swap=True)
    if name == "skip_bubbles":
        return [c for c in model(case) if c[0] != "bubble"]
    if name == "skip_splashes":
        return [c for c in model(case) if c[0] != "splash"]
    if name == "always_draw":
        return [("splash", SPLASH_CELS), ("bubble", BUBBLE_CELS)]
    raise ValueError(name)


MUTATIONS = {
    "swap_cels": "cel sets 0x7a89b0 and 0x7a893c swapped",
    "swap_pools": "splash and bubble pools swapped",
    "skip_bubbles": "bubble pool is not drawn",
    "skip_splashes": "splash pool is not drawn",
    "always_draw": "pool +0x114 not checked",
}

FIXED_CASES = [
    {"splash": 0, "bubble": 0},
    {"splash": 1, "bubble": 0},
    {"splash": 0, "bubble": 1},
    {"splash": 5, "bubble": 9},
    {"splash": 0xFFFFFFFF, "bubble": 0},
]


def make_case(rng):
    return {"splash": rng.choice([0, rng.randrange(1 << 32)]), "bubble": rng.choice([0, rng.randrange(1 << 32)])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=536)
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
    print(f"PASS: weather_floor_splashes ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
