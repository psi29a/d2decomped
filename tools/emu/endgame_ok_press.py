# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044e460 (endgame_ok_press) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python endgame_ok_press.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0044e460

FUN_0044e460 (0x0044e460..0x0044e4e2, 131 bytes) takes one stack word, a
message record (RET 4). With mouse x FUN_00468730 and y FUN_00468740, the
OK button is x in [w / 2 - 0x30, w / 2 + 0x30] and y in [h - 0x70,
h - 0x50] (w 0x71146c, h 0x711470, signed halves toward zero). A hit sets
DAT_007a0680 to 1. Either way the record's +0x18 becomes 1, DAT_007a0650,
DAT_007a0654, DAT_007a066c and DAT_007a0670 and the record's +0x1c become
0, and FUN_00420290(record) runs. It answers 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 703
NAME = "endgame_ok_press"

FUNC = 0x0044E460
MOUSE_X = 0x00468730
MOUSE_Y = 0x00468740
MSG_DONE = 0x00420290
WIDTH = 0x0071146C
HEIGHT = 0x00711470
OK_FLAG = 0x007A0680
CLEARED = (0x007A0650, 0x007A0654, 0x007A066C, 0x007A0670)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.record = machine.alloc(0x40)
        machine.hook(MOUSE_X, self._x, 0)
        machine.hook(MOUSE_Y, self._y, 0)
        machine.hook(MSG_DONE, self._done, 1)

    def _x(self, engine):
        self.calls.append(("mouse x",))
        return self.case["mx"] & 0xFFFFFFFF

    def _y(self, engine):
        self.calls.append(("mouse y",))
        return self.case["my"] & 0xFFFFFFFF

    def _done(self, engine):
        self.calls.append(("done", engine.arg(0) == self.record, self.machine.r32(self.record + 0x18),
                           self.machine.r32(self.record + 0x1C), self.machine.r32(OK_FLAG)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(WIDTH, case["w"])
    machine.w32(HEIGHT, case["h"])
    machine.w32(OK_FLAG, 0x55)
    for addr in CLEARED:
        machine.w32(addr, 0x66)
    machine.w32(rig.record + 0x18, 0x77)
    machine.w32(rig.record + 0x1C, 0x88)
    answer = machine.call(FUNC, rig.record, limit=LIMIT, require_return=True)
    return (answer, rig.calls, machine.r32(rig.record + 0x18), machine.r32(rig.record + 0x1C),
            machine.r32(OK_FLAG), [machine.r32(a) for a in CLEARED])


def signed(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, half_w=0x30, top=0x70, bottom=0x50):
    w = signed(case["w"])
    half = int(w / 2)
    left = half - half_w
    right = half + half_w
    mx = signed(case["mx"])
    my = signed(case["my"])
    h = signed(case["h"])
    hit = left <= mx <= right and h - top <= my <= h - bottom
    flag = 1 if hit else 0x55
    calls = [("mouse x",), ("mouse y",), ("done", True, 1, 0, flag)]
    return 0, calls, 1, 0, flag, [0, 0, 0, 0]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "half_width_0x20":
        return model(case, half_w=0x20)
    if name == "top_0x60":
        return model(case, top=0x60)
    if name == "bottom_0x40":
        return model(case, bottom=0x40)
    if name == "miss_clears_flag":
        answer, calls, a, b, flag, cleared = model(case)
        if flag == 0x55:
            flag = 0
            calls = [("mouse x",), ("mouse y",), ("done", True, 1, 0, 0)]
        return answer, calls, a, b, flag, cleared
    raise ValueError(name)


MUTATIONS = {
    "half_width_0x20": "OK half width 0x20",
    "top_0x60": "OK top at height - 0x60",
    "bottom_0x40": "OK bottom at height - 0x40",
    "miss_clears_flag": "a miss clears DAT_007a0680",
}


def fixed(mx, my, w=800, h=600):
    return {"mx": mx, "my": my, "w": w, "h": h}


FIXED_CASES = [
    fixed(400, 505),
    fixed(352, 488),
    fixed(448, 520),
    fixed(351, 505),
    fixed(449, 505),
    fixed(400, 487),
    fixed(400, 521),
    fixed(368, 505),
    fixed(432, 505),
    fixed(400, 530),
    fixed(400, 505, 801, 600),
    fixed(-10, 505, -100, 600),
    fixed(-50, -20, -100, 600),
]


def make_case(rng):
    w = rng.choice([640, 800, 1024])
    h = rng.choice([480, 600, 768])
    return {"mx": w // 2 + rng.randrange(-52, 53), "my": h - 0x60 + rng.randrange(-14, 15),
            "w": w, "h": h}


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
