# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ca030 (openwounds_client) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python openwounds_client.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004ca030

FUN_004ca030 (0x004ca030..0x004ca05c, 47 bytes) is the client side of the
open wounds state: ECX is the unit and one stack argument is unused (ret 4).
It reads the client frame from FUN_0044da90 and compares it unsigned with
DAT_007c78b0. When the frame is above DAT_007c78b0 it stores frame + 5 in
DAT_007c78b0 and calls FUN_004af890 with ECX = the unit, EDX = 1 and the
stack argument 0. It returns 1.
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


FUNC = 0x004CA030
FRAME = 0x007A0498
NEXT_BLEED = 0x007C78B0
BLOOD_TRAIL = 0x004AF890


class Rig:
    def __init__(self, machine):
        self.reset()
        machine.hook(BLOOD_TRAIL, self._on_blood, 1)

    def reset(self):
        self.calls = []

    def _on_blood(self, e):
        self.calls.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0


def run_case(machine, case):
    unit = machine.alloc(0x100)
    machine.w32(FRAME, case["frame"])
    machine.w32(NEXT_BLEED, case["next"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine)
        machine._oracle_rig = rig
    else:
        rig.reset()
    eax = machine.call(FUNC, case["s1"], ecx=unit, limit=LIMIT, require_return=True)
    calls = [("unit" if c == unit else c, d, s) for c, d, s in rig.calls]
    return eax, machine.r32(NEXT_BLEED), calls


def model(case, add=5, strict=True, edx=1, ret=1):
    frame, nxt = case["frame"], case["next"]
    fire = frame > nxt if strict else frame >= nxt
    calls = []
    if fire:
        nxt = (frame + add) & 0xFFFFFFFF
        calls.append(("unit", edx, 0))
    return ret, nxt, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "add_4":
        return model(case, add=4)
    if name == "not_strict":
        return model(case, strict=False)
    if name == "edx_zero":
        return model(case, edx=0)
    if name == "return_zero":
        return model(case, ret=0)
    if name == "no_fire":
        return 1, case["next"], []
    raise ValueError(name)


MUTATIONS = {
    "add_4": "DAT_007c78b0 set to frame + 4 instead of frame + 5",
    "not_strict": "blood also spawned when frame equals DAT_007c78b0",
    "edx_zero": "FUN_004af890 called with EDX 0",
    "return_zero": "returns 0 instead of 1",
    "no_fire": "FUN_004af890 is not called",
}

FIXED_CASES = [
    {"frame": 100, "next": 50, "s1": 0},
    {"frame": 100, "next": 100, "s1": 1},
    {"frame": 100, "next": 101, "s1": 2},
    {"frame": 0xFFFFFFFE, "next": 0, "s1": 3},
    {"frame": 0, "next": 0xFFFFFFFF, "s1": 4},
]


def make_case(rng):
    frame = rng.randrange(1 << 32)
    nxt = rng.choice([frame, (frame - 1) & 0xFFFFFFFF, (frame + 1) & 0xFFFFFFFF, rng.randrange(1 << 32)])
    return {"frame": frame, "next": nxt, "s1": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=525)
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
    print(f"PASS: openwounds_client ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
