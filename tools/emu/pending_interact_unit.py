# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00641f20 (pending_interact_unit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pending_interact_unit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00641f20

FUN_00641f20 (0x00641f20..0x00641f54, 55 bytes) is fastcall with a unit P in
ECX and a kind word in EDX, plus two stack words (ret 8). When P is non-null
and the dword at P is 0, it sets the dword at [P + 0x14] + 0x150 to 1 when
that pointer is non-null, then calls pending_interact_set (FUN_00460780) with
ECX = the kind word, EDX = P and the two stack words unchanged. Otherwise it
does nothing.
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

FUNC = 0x00641F20
SET = 0x00460780
SENT = 0xA5A5A5A5


class Rig:
    def __init__(self, machine, ids):
        self.reset(ids)
        machine.hook(SET, self._on_set, 2)

    def reset(self, ids):
        self.calls = []
        self.ids = ids

    def _on_set(self, e):
        p = e.mu.reg_read(UC_X86_REG_EDX)
        t = e.r32(p + 0x14) if p else 0
        flag = e.r32(t + 0x150) if t else SENT
        self.calls.append((e.mu.reg_read(UC_X86_REG_ECX), self.ids.get(p, "other"), e.arg(0), e.arg(1), flag))
        return 0x77


def run_case(machine, case):
    t = machine.alloc(0x160)
    machine.w32(t + 0x150, SENT)
    p = machine.alloc(0x20)
    machine.w32(p, case["ptype"])
    machine.w32(p + 0x14, 0 if case["null_t"] else t)
    ids = {p: "p"}
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, ids)
        machine._oracle_rig = rig
    else:
        rig.reset(ids)
    eax = machine.call(FUNC, case["s1"], case["s2"], ecx=0 if case["null_p"] else p, edx=case["kind"],
                       limit=LIMIT, require_return=True)
    return eax, rig.calls, machine.r32(t + 0x150)


def model(case, preset=True, swap=False, call=True):
    active = (not case["null_p"]) and case["ptype"] == 0
    flag = SENT
    if active and preset and not case["null_t"]:
        flag = 1
    calls = []
    if active and call:
        ecx, edx = (case["kind"], "p") if not swap else ("p", case["kind"])
        calls.append((ecx, edx, case["s1"], case["s2"], flag))
    if calls:
        eax = 0x77
    elif case["null_p"]:
        eax = 0
    else:
        eax = case["ptype"]
    return eax, calls, flag


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "no_preset":
        return model(case, preset=False)
    if name == "swapped_regs":
        return model(case, swap=True)
    if name == "no_call":
        return model(case, call=False)
    if name == "ignore_type":
        c = dict(case)
        c["ptype"] = 0
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "no_preset": "T +0x150 not set before the call",
    "swapped_regs": "kind and P swapped between ECX and EDX",
    "no_call": "pending_interact_set not called",
    "ignore_type": "dword at P not checked for 0",
}

FIXED_CASES = [
    {"null_p": True, "ptype": 0, "null_t": False, "kind": 0x13, "s1": 1, "s2": 2},
    {"null_p": False, "ptype": 1, "null_t": False, "kind": 0x13, "s1": 1, "s2": 2},
    {"null_p": False, "ptype": 0, "null_t": True, "kind": 5, "s1": 3, "s2": 4},
    {"null_p": False, "ptype": 0, "null_t": False, "kind": 0x13, "s1": 0xFFFFFFFF, "s2": 9},
]


def make_case(rng):
    return {"null_p": rng.random() < 0.15, "ptype": rng.choice([0, 0, 0, 1, 2]),
            "null_t": rng.random() < 0.25, "kind": rng.randrange(0x30),
            "s1": rng.randrange(1 << 32), "s2": rng.randrange(1 << 32)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=547)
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
    print(f"PASS: pending_interact_unit ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
