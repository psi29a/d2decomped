# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058ccf0 (a5q5_alert) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q5_alert.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0058ccf0

FUN_0058ccf0 (0x0058ccf0..0x0058cd1f, 50 bytes) is the act 5 quest 5 "!"
check. ECX is the quest record, EDX the message, and there are three stack
arguments (ret 0xc). When EDX is not 0x203, or the byte at record +0x0c is
not 1, it returns 0 (only AL is cleared). Otherwise it calls
FUN_0065c310 with the second stack argument, the dword at record +0xe0 and 0,
and returns that result with AL replaced by 1 when the result is 0 and by 0
otherwise.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x0058CCF0
TEST_BIT = 0x0065C310
MSG = 0x203


class Rig:
    def __init__(self, machine, case):
        self.reset(case)
        machine.hook(TEST_BIT, self.on_test, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def on_test(self, e):
        self.calls.append((e.arg(0), e.arg(1), e.arg(2)))
        return self.case["ret_val"]


def run_case(machine, case):
    rec = machine.alloc(0x100)
    machine.mu.mem_write(rec + 0x0C, bytes([case["state"]]))
    machine.w32(rec + 0xE0, case["bits"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case)
        machine._oracle_rig = rig
    else:
        rig.reset(case)
    rig_calls = rig.calls
    eax = machine.call(FUNC, case["s1"], case["s2"], case["s3"], ecx=rec, edx=case["msg"],
                       limit=LIMIT, require_return=True)
    return eax, rig_calls


def model(case, msg=MSG, state=1, invert=False, zero_upper=False, arg_index="s2"):
    if case["msg"] != msg or case["state"] != state:
        return 0, []
    r = case["ret_val"]
    bit = 1 if r == 0 else 0
    if invert:
        bit = 0 if r == 0 else 1
    eax = bit if zero_upper else ((r & 0xFFFFFF00) | bit)
    return eax, [(case[arg_index], case["bits"], 0)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "msg_204":
        return model(case, msg=0x204)
    if name == "state_2":
        return model(case, state=2)
    if name == "not_inverted":
        return model(case, invert=True)
    if name == "zero_upper":
        return model(case, zero_upper=True)
    if name == "first_stack_arg":
        return model(case, arg_index="s1")
    if name == "ignore_state":
        return model(dict(case, state=1))
    raise ValueError(name)


MUTATIONS = {
    "msg_204": "message 0x204 accepted instead of 0x203",
    "state_2": "record +0x0c compared with 2 instead of 1",
    "not_inverted": "result not inverted (sete)",
    "zero_upper": "upper bytes of the result cleared",
    "first_stack_arg": "first stack argument passed instead of the second",
    "ignore_state": "record +0x0c not checked",
}

FIXED_CASES = [
    {"msg": 0x203, "state": 1, "bits": 0xB17, "s1": 0x51, "s2": 0x52, "s3": 0x53, "ret_val": 0},
    {"msg": 0x203, "state": 1, "bits": 0xB17, "s1": 0x51, "s2": 0x52, "s3": 0x53, "ret_val": 0x12345601},
    {"msg": 0x203, "state": 2, "bits": 0xB17, "s1": 1, "s2": 2, "s3": 3, "ret_val": 0},
    {"msg": 0x204, "state": 1, "bits": 0xB17, "s1": 1, "s2": 2, "s3": 3, "ret_val": 0},
    {"msg": 0x203, "state": 1, "bits": 0x999, "s1": 7, "s2": 8, "s3": 9, "ret_val": 0xABCD0000},
]


def make_case(rng):
    return {
        "msg": rng.choice([0x203, 0x203, 0x204, rng.randrange(1 << 32)]),
        "state": rng.choice([1, 1, 2, rng.randrange(256)]),
        "bits": rng.randrange(1 << 32),
        "s1": rng.randrange(1 << 32),
        "s2": rng.randrange(1 << 32),
        "s3": rng.randrange(1 << 32),
        "ret_val": rng.choice([0, rng.randrange(1 << 32)]),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=532)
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
    print(f"PASS: a5q5_alert ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
