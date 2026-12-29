# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044d360 (endgame_key_down) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python endgame_key_down.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0044d360

FUN_0044d360 (0x0044d360..0x0044d38b, 46 bytes) is the endgame screen's
key-down handler: stdcall with one stack argument, the message (ret 4). When
bit 30 of the dword at message +0x0c is clear it stores 1 in DAT_007a0608;
when that bit is set DAT_007a0608 is left alone. It then stores 1 at message
+0x18 and 0 at message +0x1c, calls FUN_00420290 with the message, and
returns that call's EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x0044D360
FLAG = 0x007A0608
BREAK_ADD = 0x00420290
REPEAT_BIT = 0x40000000


class Rig:
    def __init__(self, machine, ret_val):
        self.reset(ret_val)
        machine.hook(BREAK_ADD, self._on_break, 1)

    def reset(self, ret_val):
        self.calls = []
        self.ret_val = ret_val

    def _on_break(self, e):
        msg = e.arg(0)
        self.calls.append((msg, e.r32(msg + 0x18), e.r32(msg + 0x1C)))
        return self.ret_val


def run_case(machine, case):
    msg = machine.alloc(0x20)
    machine.w32(msg + 0x0C, case["flags"])
    machine.w32(msg + 0x18, case["old18"])
    machine.w32(msg + 0x1C, case["old1c"])
    machine.w32(FLAG, case["flag_before"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["ret_val"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["ret_val"])
    eax = machine.call(FUNC, msg, limit=LIMIT, require_return=True)
    calls = [("message" if m == msg else m, a, b) for m, a, b in rig.calls]
    return eax, machine.r32(FLAG), calls


def model(case, set_flag=True, bit=REPEAT_BIT, store18=1, store1c=0):
    flag = case["flag_before"]
    if set_flag and not case["flags"] & bit:
        flag = 1
    return case["ret_val"], flag, [("message", store18, store1c)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "ignore_repeat_bit":
        return model(case, set_flag=True, bit=0)
    if name == "inverted_repeat_bit":
        flag = case["flag_before"]
        if case["flags"] & REPEAT_BIT:
            flag = 1
        return case["ret_val"], flag, [("message", 1, 0)]
    if name == "no_flag_store":
        return model(case, set_flag=False)
    if name == "keep_msg_18":
        return model(case, store18=case["old18"])
    if name == "keep_msg_1c":
        return model(case, store1c=case["old1c"])
    if name == "wrong_return":
        ret, flag, calls = model(case)
        return ret ^ 0xFFFFFFFF, flag, calls
    raise ValueError(name)


MUTATIONS = {
    "ignore_repeat_bit": "DAT_007a0608 set even for a repeated key",
    "inverted_repeat_bit": "DAT_007a0608 set only when bit 30 is set",
    "no_flag_store": "DAT_007a0608 is not set",
    "keep_msg_18": "message +0x18 not set to 1",
    "keep_msg_1c": "message +0x1c not cleared",
    "wrong_return": "FUN_00420290 result not returned",
}

FIXED_CASES = [
    {"flags": 0, "old18": 5, "old1c": 6, "flag_before": 0, "ret_val": 0x55},
    {"flags": REPEAT_BIT, "old18": 5, "old1c": 6, "flag_before": 0, "ret_val": 0x66},
    {"flags": REPEAT_BIT | 0x1234, "old18": 0, "old1c": 0, "flag_before": 7, "ret_val": 0},
    {"flags": 0xBFFFFFFF, "old18": 9, "old1c": 9, "flag_before": 3, "ret_val": 0xFFFFFFFF},
]


def make_case(rng):
    return {
        "flags": rng.choice([0, REPEAT_BIT, rng.randrange(1 << 32)]),
        "old18": rng.randrange(1 << 32),
        "old1c": rng.randrange(1 << 32),
        "flag_before": rng.choice([0, 1, rng.randrange(1 << 32)]),
        "ret_val": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=522)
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
    print(f"PASS: endgame_key_down ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
