# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058bc00 (anya_personalize) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python anya_personalize.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058bc00

FUN_0058bc00 (0x0058bc00..0x0058bc30, 49 bytes) is Anya's personalize
reward step. ECX is the quest record and EDX the player unit. It pushes EDX
and calls player_data (FUN_006221a0), reads the byte at quest +0x6d as an
index, and takes the quest bits pointer at player data + index * 4 + 0x10.
It then calls FUN_0065c360(bits, 0x26, 0), FUN_0065c3a0(bits, 0x26, 1) and
FUN_0065c310(bits, 0x26, 0xf), and returns the last call's EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x0058BC00
PLAYER_DATA = 0x006221A0
CLEAR_BIT = 0x0065C360
SET_BIT = 0x0065C3A0
TEST_BIT = 0x0065C310
INDEX_OFF = 0x6D


class Rig:
    def __init__(self, machine, pdata, bits, rets):
        self.reset(pdata, bits, rets)
        machine.hook(PLAYER_DATA, self._on_pdata, 1)
        machine.hook(CLEAR_BIT, self._mk("clear", 0), 3)
        machine.hook(SET_BIT, self._mk("set", 1), 3)
        machine.hook(TEST_BIT, self._mk("test", 2), 3)

    def reset(self, pdata, bits, rets):
        self.calls = []
        self.pdata = pdata
        self.bits = bits
        self.rets = rets

    def _on_pdata(self, e):
        self.calls.append(("player_data", e.arg(0)))
        return self.pdata

    def _mk(self, kind, i):
        def hook(e):
            a0 = e.arg(0)
            self.calls.append((kind, "quest_bits" if a0 == self.bits else a0, e.arg(1), e.arg(2)))
            return self.rets[i]
        return hook


def run_case(machine, case):
    quest = machine.alloc(0x80)
    player = machine.alloc(0x100)
    pdata = machine.alloc(0x80)
    slots = [machine.alloc(0x40) for _ in range(8)]
    for i, s in enumerate(slots):
        machine.w32(pdata + 0x10 + 4 * i, s)
    machine.mu.mem_write(quest + INDEX_OFF, bytes([case["index"]]))
    bits = slots[case["index"]]
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, pdata, bits, case["rets"])
        machine._oracle_rig = rig
    else:
        rig.reset(pdata, bits, case["rets"])
    eax = machine.call(FUNC, ecx=quest, edx=player, limit=LIMIT, require_return=True)
    calls = []
    for entry in rig.calls:
        if entry[0] == "player_data":
            calls.append(("player_data", "player" if entry[1] == player else entry[1]))
        else:
            calls.append(entry)
    return eax, calls


def model(case, quest_id=0x26, clear_val=0, set_val=1, test_val=0xF, order=("clear", "set", "test")):
    vals = {"clear": clear_val, "set": set_val, "test": test_val}
    rets = {"clear": case["rets"][0], "set": case["rets"][1], "test": case["rets"][2]}
    calls = [("player_data", "player")]
    for k in order:
        calls.append((k, "quest_bits", quest_id, vals[k]))
    return rets[order[-1]], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_25":
        return model(case, quest_id=0x25)
    if name == "clear_val_1":
        return model(case, clear_val=1)
    if name == "set_val_0":
        return model(case, set_val=0)
    if name == "test_val_e":
        return model(case, test_val=0xE)
    if name == "swap_clear_set":
        return model(case, order=("set", "clear", "test"))
    if name == "skip_test":
        return model(case, order=("clear", "set"))
    raise ValueError(name)


MUTATIONS = {
    "quest_25": "quest id 0x25 used instead of 0x26",
    "clear_val_1": "FUN_0065c360 given 1 instead of 0",
    "set_val_0": "FUN_0065c3a0 given 0 instead of 1",
    "test_val_e": "FUN_0065c310 given 0xe instead of 0xf",
    "swap_clear_set": "FUN_0065c360 and FUN_0065c3a0 swapped",
    "skip_test": "FUN_0065c310 not called",
}

FIXED_CASES = [
    {"index": 0, "rets": [1, 2, 3]},
    {"index": 3, "rets": [4, 5, 6]},
    {"index": 7, "rets": [0, 0, 0xFFFFFFFF]},
]


def make_case(rng):
    return {"index": rng.randrange(8), "rets": [rng.randrange(1 << 32) for _ in range(3)]}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=531)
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
    print(f"PASS: anya_personalize ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
