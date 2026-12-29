# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a40d0 (quest_log_player_info) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_log_player_info.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a40d0

FUN_004a40d0 (0x004a40d0..0x004a410f, 64 bytes) takes the source of the
S->C 0x52 player quest info in ECX and returns nothing meaningful. It copies
42 bytes (10 dwords and a word) from ECX to DAT_007bf355 and clears the byte
DAT_007bf2b0. When get_7bc9d7 (FUN_00483350) returns nonzero it stops there.
Otherwise, when DAT_007bf298 is 2 it calls FUN_004a23d0, and then it calls
FUN_004a3220(DAT_007c0255, 1).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x004A40D0
DEST = 0x007BF355
PRESS = 0x007BF2B0
FLAG = 0x007BC9D7
STATE = 0x007BF298
ACT = 0x007C0255
GET_FLAG = 0x00483350
REFRESH = 0x004A23D0
SELECT = 0x004A3220


class Rig:
    def __init__(self, machine):
        self.calls = []
        machine.hook(REFRESH, self._on_refresh, 0)
        machine.hook(SELECT, self._on_select, 2)

    def _on_refresh(self, e):
        self.calls.append(("refresh",))
        return 0

    def _on_select(self, e):
        self.calls.append(("select", e.arg(0), e.arg(1)))
        return 0


RIG = {}


def run_case(machine, case):
    if "rig" not in RIG:
        RIG["rig"] = Rig(machine)
    rig = RIG["rig"]
    rig.calls = []
    src = machine.put(bytes(case["data"]) + b"\x99\x99")
    machine.mu.mem_write(DEST - 1, b"\xee" * 44)
    machine.mu.mem_write(PRESS, bytes([case["press"]]))
    machine.mu.mem_write(FLAG, bytes([case["flag"]]))
    machine.w32(STATE, case["state"])
    machine.w32(ACT, case["act"])
    machine.call(FUNC, ecx=src, limit=LIMIT, require_return=True)
    return list(machine.read(DEST - 1, 44)), machine.read(PRESS, 1)[0], list(rig.calls)


def model(case, length=42, refresh_state=2, select_arg=1, clear_press=True):
    dest = [0xEE] * 44
    for i in range(length):
        dest[1 + i] = case["data"][i]
    press = 0 if clear_press else case["press"]
    calls = []
    if case["flag"] == 0:
        if case["state"] == refresh_state:
            calls.append(("refresh",))
        calls.append(("select", case["act"], select_arg))
    return dest, press, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "copy_40":
        return model(case, length=40)
    if name == "refresh_state_1":
        return model(case, refresh_state=1)
    if name == "select_zero":
        return model(case, select_arg=0)
    if name == "keep_press":
        return model(case, clear_press=False)
    if name == "ignore_flag":
        c = dict(case)
        c["flag"] = 0
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "copy_40": "only 40 bytes copied",
    "refresh_state_1": "FUN_004a23d0 called when DAT_007bf298 is 1",
    "select_zero": "FUN_004a3220 second argument 0",
    "keep_press": "DAT_007bf2b0 not cleared",
    "ignore_flag": "get_7bc9d7 result ignored",
}


def mk(flag, state, press=0x5A, act=3, seed=1):
    return {"flag": flag, "state": state, "press": press, "act": act,
            "data": [(i * 29 + seed) & 0xFF for i in range(42)]}


FIXED_CASES = [
    mk(0, 2),
    mk(0, 1),
    mk(1, 2),
    mk(0, 0, act=0x12345678),
    mk(2, 2),
    mk(0, 2, press=0),
]


def make_case(rng):
    return mk(rng.choice([0, 0, 1]), rng.choice([0, 1, 2, 2, 3]), press=rng.randrange(256),
              act=rng.randrange(6), seed=rng.randrange(256))

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=556)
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
    print(f"PASS: quest_log_player_info ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
