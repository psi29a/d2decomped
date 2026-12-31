# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a5a40 (window_controls_cycle) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python window_controls_cycle.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a5a40

FUN_004a5a40 (0x004a5a40..0x004a5aae, 111 bytes) handles a window-controls
click. It takes one stack message (ret 4). When the leave flag
FUN_0044da30() is nonzero it only clears the message's +0x18 and returns.
Otherwise it remembers DAT_007c02b0 and calls FUN_004a45c0(ECX -1) again
while the entry of the table DAT_00724264 for the new DAT_007c02b0 (stride
10) is 0x39. When DAT_007c02b0 changed it calls FUN_004b9a00(1, 0, 0, 0,
0). Then the message's +0x18 is 1 and +0x1c is 0, and FUN_00420290(message)
is called. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000
SEED = 662
NAME = "window_controls_cycle"

FUNC = 0x004A5A40
LEAVE = 0x0044DA30
STEP = 0x004A45C0
SOUND = 0x004B9A00
DONE = 0x00420290
TABLE = 0x00724264
INDEX = 0x007C02B0
STRIDE = 10
SKIP = 0x39

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.msg = 0
        self.steps = []
        self.calls = []
        machine.hook(LEAVE, self._leave, 0)
        machine.hook(STEP, self._step, 0)
        machine.hook(SOUND, self._sound, 3)
        machine.hook(DONE, self._done, 1)

    def _leave(self, e):
        self.calls.append(("leave",))
        return self.case["leave"]

    def _step(self, e):
        self.calls.append(("step", e.mu.reg_read(emu.UC_X86_REG_ECX)))
        nxt = self.steps.pop(0)
        e.w32(INDEX, nxt)
        return 0

    def _sound(self, e):
        self.calls.append(("sound", e.mu.reg_read(emu.UC_X86_REG_ECX), e.mu.reg_read(emu.UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def _done(self, e):
        self.calls.append(("done", e.arg(0) == self.msg))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    rig.steps = list(case["steps"])
    table = machine.alloc(0x200)
    machine.w32(TABLE, table)
    for i in range(0x30):
        machine.w32(table + i * STRIDE, 0)
    for i in case["skip"]:
        machine.w32(table + i * STRIDE, SKIP)
    machine.w32(INDEX, case["start"])
    msg = machine.alloc(0x40)
    rig.msg = msg
    machine.w32(msg + 0x18, 0x55555555)
    machine.w32(msg + 0x1C, 0x55555555)
    machine.call(FUNC, msg, limit=LIMIT, require_return=True)
    return (machine.r32(msg + 0x18), machine.r32(msg + 0x1C), machine.r32(INDEX)), rig.calls


def model(case, skip=SKIP, stride=STRIDE):
    calls = [("leave",)]
    if case["leave"] != 0:
        return (0, 0x55555555, case["start"]), calls
    index = case["start"]
    steps = list(case["steps"])
    while True:
        calls.append(("step", 0xFFFFFFFF))
        index = steps.pop(0)
        if index not in case["skip"] or skip != SKIP:
            break
    if index != case["start"]:
        calls.append(("sound", 1, 0, 0, 0, 0))
    calls.append(("done", True))
    return (1, 0, index), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "skip_38":
        return model(case, skip=0x38)
    if name == "no_loop":
        calls = [("leave",)]
        if case["leave"] != 0:
            return (0, 0x55555555, case["start"]), calls
        calls.append(("step", 0xFFFFFFFF))
        index = case["steps"][0]
        if index != case["start"]:
            calls.append(("sound", 1, 0, 0, 0, 0))
        calls.append(("done", True))
        return (1, 0, index), calls
    if name == "sound_always":
        out, calls = model(case)
        if case["leave"] == 0 and not any(c[0] == "sound" for c in calls):
            calls = calls[:-1] + [("sound", 1, 0, 0, 0, 0), calls[-1]]
        return out, calls
    if name == "leave_sets_one":
        out, calls = model(case)
        if case["leave"] != 0:
            out = (1, out[1], out[2])
        return out, calls
    raise ValueError(name)


MUTATIONS = {
    "skip_38": "table value 0x38 skipped instead of 0x39",
    "no_loop": "step called only once",
    "sound_always": "sound played even when the index did not change",
    "leave_sets_one": "leave flag sets message +0x18 to 1",
}

FIXED_CASES = [
    {"leave": 0, "start": 1, "steps": [2], "skip": []},
    {"leave": 1, "start": 1, "steps": [2], "skip": []},
    {"leave": 0, "start": 1, "steps": [1], "skip": []},
    {"leave": 0, "start": 1, "steps": [3, 4, 5], "skip": [3, 4]},
    {"leave": 0, "start": 3, "steps": [4, 3], "skip": [4]},
    {"leave": 0, "start": 2, "steps": [6, 7], "skip": [6]},
    {"leave": 2, "start": 2, "steps": [6], "skip": []},
]


def make_case(rng):
    start = rng.randrange(0, 10)
    steps = [rng.randrange(0, 10) for _ in range(rng.randrange(1, 5))]
    steps[-1] = rng.choice([steps[-1], start])
    skip = [i for i in range(10) if rng.random() < 0.4]
    if steps[-1] in skip:
        skip.remove(steps[-1])
    return {"leave": rng.choice([0, 0, 0, 1]), "start": start, "steps": steps, "skip": skip}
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
