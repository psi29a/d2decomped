# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00543d50 (quest_talk_closed) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_talk_closed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00543d50

FUN_00543d50 (0x00543d50..0x00543d7a, 45 bytes) is fastcall with one stack
argument (ret 4): ECX, EDX and the stack dword. It builds a 7-dword event
record on the stack, of which it writes the first four: +0x00 = ECX,
+0x04 = 2 (the "talk closed" event), +0x08 = the stack argument, +0x0c = EDX.
It then calls FUN_005438e0 with EDI pointing at that record and the stack
arguments 1 and 1, and returns FUN_005438e0's EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x00543D50
DISPATCH = 0x005438E0


class Rig:
    def __init__(self, machine, ret_val):
        self.reset(ret_val)
        machine.hook(DISPATCH, self._on_dispatch, 2)

    def reset(self, ret_val):
        self.calls = []
        self.ret_val = ret_val

    def _on_dispatch(self, e):
        edi = e.mu.reg_read(UC_X86_REG_EDI)
        rec = tuple(e.r32(edi + 4 * i) for i in range(4))
        self.calls.append((rec, e.arg(0), e.arg(1)))
        return self.ret_val


def run_case(machine, case):
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["ret_val"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["ret_val"])
    eax = machine.call(FUNC, case["s1"], ecx=case["ecx"], edx=case["edx"], limit=LIMIT, require_return=True)
    return eax, rig.calls


def predict(case):
    return case["ret_val"], [((case["ecx"], 2, case["s1"], case["edx"]), 1, 1)]


def mutated_predict(name, case):
    ret, calls = predict(case)
    (c0, c1, c2, c3), a0, a1 = calls[0]
    if name == "event_1":
        c1 = 1
    elif name == "swap_stack_edx":
        c2, c3 = c3, c2
    elif name == "drop_ecx":
        c0 = 0
    elif name == "zero_args":
        a0 = a1 = 0
    elif name == "wrong_return":
        ret ^= 0xFFFFFFFF
    return ret, [((c0, c1, c2, c3), a0, a1)]


MUTATIONS = {
    "event_1": "record +0x04 set to 1 instead of 2",
    "swap_stack_edx": "stack argument and EDX swapped in +0x08/+0x0c",
    "drop_ecx": "ECX not stored at record +0x00",
    "zero_args": "FUN_005438e0 called with 0, 0 instead of 1, 1",
    "wrong_return": "FUN_005438e0 result not returned",
}

FIXED_CASES = [
    {"ecx": 0x11110000, "edx": 0x22220000, "s1": 0x33330000, "ret_val": 0x12345678},
    {"ecx": 0, "edx": 0xFFFFFFFF, "s1": 1, "ret_val": 0},
]


def make_case(rng):
    return {k: rng.randrange(1 << 32) for k in ("ecx", "edx", "s1", "ret_val")}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=518)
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
    print(f"PASS: quest_talk_closed ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
