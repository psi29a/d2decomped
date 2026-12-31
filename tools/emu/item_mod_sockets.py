# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0065d220 (item_mod_sockets) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_mod_sockets.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0065d220

FUN_0065d220 (0x0065d220..0x0065d26f, 80 bytes) takes seven stack words
(ret 0x1c): the item, the modifier record and five unread words. A null
modifier is the fatal path (line 0x312) and is left out of this oracle.
Otherwise FUN_006280d0(item, 0x800, 1) sets the socketed flag and
item_set_sockets FUN_0062be00(item, modifier +4) applies the socket count,
and EAX returns 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 595
NAME = "item_mod_sockets"

FUNC = 0x0065D220
SET_FLAG = 0x006280D0
SET_SOCKETS = 0x0062BE00


class Rig:
    def __init__(self, machine):
        self.calls = []
        self.item = 0
        self.mod = 0
        machine.hook(SET_FLAG, self._flag, 3)
        machine.hook(SET_SOCKETS, self._sockets, 2)

    def _flag(self, e):
        self.calls.append(("flag", e.arg(0) == self.item, e.arg(1), e.arg(2)))
        return 0

    def _sockets(self, e):
        self.calls.append(("sockets", e.arg(0) == self.item, e.arg(1)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.calls = []
    rig.item = machine.alloc(0x20)
    rig.mod = machine.alloc(0x10)
    machine.w32(rig.mod + 4, case["count"])
    eax = machine.call(FUNC, rig.item, rig.mod, *case["rest"], limit=LIMIT, require_return=True)
    return eax, rig.calls


def model(case, flag=0x800, on=1, ret=1):
    return ret, [("flag", True, flag, on), ("sockets", True, case["count"])]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_400":
        return model(case, flag=0x400)
    if name == "flag_off":
        return model(case, on=0)
    if name == "return_0":
        return model(case, ret=0)
    if name == "count_plus_1":
        c = dict(case)
        c["count"] = case["count"] + 1
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "flag_400": "flag 0x400 set instead of 0x800",
    "flag_off": "socketed flag cleared instead of set",
    "return_0": "returns 0 instead of 1",
    "count_plus_1": "socket count one higher",
}

FIXED_CASES = [
    {"count": 3, "rest": [0, 0, 0, 0, 0]},
    {"count": 0, "rest": [1, 2, 3, 4, 5]},
    {"count": 6, "rest": [9, 8, 7, 6, 5]},
    {"count": 0xFFFFFFFF, "rest": [0, 0, 0, 0, 0]},
]


def make_case(rng):
    return {"count": rng.randrange(0, 8), "rest": [rng.randrange(0, 1000) for _ in range(5)]}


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
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
