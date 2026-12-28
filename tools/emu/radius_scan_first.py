# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c5e30 (radius_scan_first) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python radius_scan_first.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c5e30

FUN_004c5e30 (0x004c5e30..0x004c5e62, 53 bytes) is stdcall with three stack
arguments (ret 0xc) and keeps the incoming ECX and EDX. It clears a local
result slot and calls the radius scan FUN_004c5c40 with ECX, EDX, the first
two stack arguments, the third stack argument OR 0xa783, the callback
LAB_004c5e20, the result slot and 0. It returns the result slot, which the
callback LAB_004c5e20 fills in (it counts through [ecx + 8]).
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

FUNC = 0x004C5E30
SCAN = 0x004C5C40
CALLBACK = 0x004C5E20
FLAG = 0xA783


class Rig:
    def __init__(self, machine, case):
        self.reset(case)
        machine.hook(SCAN, self._on_scan, 6)

    def reset(self, case):
        self.calls = []
        self.case = case

    def _on_scan(self, e):
        slot = e.arg(4)
        self.calls.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.r32(slot), e.arg(5)))
        if self.case["write"]:
            e.w32(slot, self.case["result"])
        return 0


def run_case(machine, case):
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case)
        machine._oracle_rig = rig
    else:
        rig.reset(case)
    eax = machine.call(FUNC, case["a1"], case["a2"], case["a3"], ecx=case["ecx"], edx=case["edx"],
                       limit=LIMIT, require_return=True)
    return eax, rig.calls


def model(case, flag=FLAG, callback=CALLBACK, ret_slot=True, zero_slot=True):
    slot0 = 0 if zero_slot else 0xFFFFFFFF
    call = (case["ecx"], case["edx"], case["a1"], case["a2"], case["a3"] | flag, callback, slot0, 0)
    res = case["result"] if case["write"] else slot0
    return (res if ret_slot else 0), [call]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_a782":
        return model(case, flag=0xA782)
    if name == "no_flag":
        return model(case, flag=0)
    if name == "wrong_callback":
        return model(case, callback=CALLBACK + 0x10)
    if name == "return_scan":
        return model(case, ret_slot=False)
    raise ValueError(name)


MUTATIONS = {
    "flag_a782": "third argument ORed with 0xa782",
    "no_flag": "third argument passed without 0xa783",
    "wrong_callback": "callback pointer is not LAB_004c5e20",
    "return_scan": "returns the scan's EAX instead of the slot",
}

FIXED_CASES = [
    {"ecx": 0x1111, "edx": 0x2222, "a1": 3, "a2": 4, "a3": 3, "write": True, "result": 1},
    {"ecx": 0x3333, "edx": 0x4444, "a1": 5, "a2": 6, "a3": 0x20003, "write": True, "result": 7},
    {"ecx": 0, "edx": 0, "a1": 0, "a2": 0, "a3": 0, "write": False, "result": 0},
    {"ecx": 0xABCD, "edx": 0x1234, "a1": 9, "a2": 8, "a3": 0xFFFF0000, "write": True, "result": 0x55},
]


def make_case(rng):
    return {"ecx": rng.randrange(1 << 32), "edx": rng.randrange(1 << 32),
            "a1": rng.randrange(1 << 32), "a2": rng.randrange(1 << 32),
            "a3": rng.choice([3, 0x20003, rng.randrange(1 << 32)]),
            "write": rng.random() < 0.8, "result": rng.randrange(1 << 16)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=543)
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
    print(f"PASS: radius_scan_first ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
