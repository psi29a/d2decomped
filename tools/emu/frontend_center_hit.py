# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044e4f0 (frontend_center_hit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python frontend_center_hit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0044e4f0

FUN_0044e4f0 (0x0044e4f0..0x0044e593, 163 bytes) tests the mouse against
a centered rectangle. One stack word (ret 4) is a control pointer. It
takes half of the signed width at 0x71146c, minus 0x30, and the height
at 0x711470 minus 0x50, and clears dword 0x7a0680. The mouse x is
FUN_00468730 and the mouse y is FUN_00468740. The point is inside when
x is at least left and at most left + 0x60, and y is at least bottom -
0x20 and at most bottom. On a hit it stores 1 at 0x7a0608. On a miss it
clears 0x7a0650, 0x7a0654, 0x7a066c and 0x7a0670. Both paths store 1 at
control +0x18 and 0 at control +0x1c, then call FUN_00420290 with the
control. The mouse reads run; FUN_00420290 is stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 768
NAME = "frontend_center_hit"

FUNC = 0x0044E4F0
DONE = 0x00420290
WIDTH = 0x0071146C
HEIGHT = 0x00711470
MOUSE_X = 0x007A6AB0
MOUSE_Y = 0x007A6AAC
G680 = 0x007A0680
G608 = 0x007A0608
MISS = (0x007A0650, 0x007A0654, 0x007A066C, 0x007A0670)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.ctrl = machine.alloc(0x30)
        self.calls = []
        machine.hook(DONE, self._done, 1)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.ctrl:
            return "control"
        return "other"

    def _done(self, e):
        self.calls.append(("done", self.label(e.arg(0))))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(WIDTH, snap["width"])
    machine.w32(HEIGHT, snap["height"])
    machine.w32(MOUSE_X, snap["mx"])
    machine.w32(MOUSE_Y, snap["my"])
    for addr in (G680, G608) + MISS:
        machine.w32(addr, 0xEEEEEEEE)
    machine.w32(rig.ctrl + 0x18, 0x11111111)
    machine.w32(rig.ctrl + 0x1C, 0x22222222)
    machine.call(FUNC, rig.ctrl, limit=LIMIT, require_return=True)
    return {
        "g680": machine.r32(G680),
        "g608": machine.r32(G608),
        "miss": [machine.r32(a) for a in MISS],
        "c18": machine.r32(rig.ctrl + 0x18),
        "c1c": machine.r32(rig.ctrl + 0x1C),
        "calls": list(rig.calls),
    }


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def half(v):
    v = signed(v)
    return int(v / 2)


def model(case, span=0x60, band=0x20):
    left = half(case["width"]) - 0x30
    bottom = signed(case["height"]) - 0x50
    mx = signed(case["mx"])
    my = signed(case["my"])
    hit = left <= mx <= left + span and (bottom - band) <= my <= bottom
    out = {
        "g680": 0,
        "g608": 1 if hit else 0xEEEEEEEE,
        "miss": [0xEEEEEEEE] * 4 if hit else [0, 0, 0, 0],
        "c18": 1,
        "c1c": 0,
        "calls": [("done", "control")],
    }
    return out


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "span_0x50":
        return model(case, span=0x50)
    if name == "band_0x10":
        return model(case, band=0x10)
    if name == "hit_flag_ignored":
        out = model(case)
        out["g608"] = 0xEEEEEEEE
        return out
    if name == "miss_not_cleared":
        out = model(case)
        out["miss"] = [0xEEEEEEEE] * 4
        return out
    raise ValueError(name)


MUTATIONS = {
    "span_0x50": "horizontal span 0x50 instead of 0x60",
    "band_0x10": "vertical band 0x10 instead of 0x20",
    "hit_flag_ignored": "dword 0x7a0608 not set on a hit",
    "miss_not_cleared": "miss globals not cleared",
}


def case(width, height, mx, my):
    return {"width": width, "height": height, "mx": mx, "my": my}


FIXED_CASES = [
    case(800, 600, 400 - 0x30, 600 - 0x50),
    case(800, 600, 400 - 0x30 + 0x60, 600 - 0x50),
    case(800, 600, 400 - 0x30 - 1, 600 - 0x50),
    case(800, 600, 400 - 0x30 + 0x61, 600 - 0x50),
    case(800, 600, 400 - 0x30, 600 - 0x50 - 0x20),
    case(800, 600, 400 - 0x30, 600 - 0x50 - 0x21),
    case(800, 600, 400 - 0x30, 600 - 0x50 + 1),
    case(801, 600, 370, 550),
    case(800, 600, 390, 540),
]


def make_case(rng):
    width = rng.choice([640, 800, 801, 1024])
    height = rng.choice([480, 600, 768])
    left = half(width) - 0x30
    bottom = height - 0x50
    return case(width, height, left + rng.randrange(-2, 0x63), bottom + rng.randrange(-0x22, 3))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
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
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
