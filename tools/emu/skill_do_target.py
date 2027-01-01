# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005d2090 (skill_do_target) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_do_target.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005d2090

FUN_005d2090 (0x005d2090..0x005d2131, 161 bytes) starts a skill on a
target. ECX is passed through, EDX is the target or null, and two stack
words (ret 8) are the skill id and a second argument. It answers 0 when
the skill id is negative or not below the skill count at txt +0xba0,
where txt is the pointer at 0x744304. The skill row is txt +0xb98 plus
id times 0x23c. It answers 0 when the signed word at row +0x48 is not
positive or is not below the count at txt +0xb6c. When the target is not
null it sets bit 0x40 of the dword at target +0xc4. It calls
FUN_006510c0 with the target's dword +4, or -1 when the target is null,
then 0, then the address of the skill id. It then calls FUN_0056ecb0
with ECX unchanged, EDX the possibly rewritten skill id plus that signed
word, and stack arguments target, the original skill id, the second
argument, and five zeros. It answers 1. The callees are stubbed and
recorded with pointer labels.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 764
NAME = "skill_do_target"

FUNC = 0x005D2090
SPAN = 0x006510C0
DO = 0x0056ECB0
TXT_PTR = 0x00744304
ROWS = 4
STRIDE = 0x23C


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.txt = machine.alloc(0xC00)
        self.rows = machine.alloc(STRIDE * ROWS)
        self.target = machine.alloc(0x100)
        self.owner = machine.alloc(0x20)
        self.selfp = machine.alloc(0x10)
        self.calls = []
        machine.w32(TXT_PTR, self.txt)
        machine.hook(SPAN, self._span, 3)
        machine.hook(DO, self._do, 8)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.target:
            return "target"
        if ptr == self.owner:
            return "owner"
        if ptr == self.selfp:
            return "self"
        return "other"

    def _span(self, e):
        slot = e.arg(2)
        self.calls.append(("span", e.arg(0) if e.arg(0) == 0xFFFFFFFF else self.label(e.arg(0)),
                           e.arg(1), "skill" if slot else "null"))
        if slot and self.case["rewrite"] is not None:
            self.machine.w32(slot, self.case["rewrite"])
        return 0

    def _do(self, e):
        self.calls.append(("do", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           self.label(e.arg(0)), e.arg(1), e.arg(2),
                           e.arg(3), e.arg(4), e.arg(5), e.arg(6), e.arg(7)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(rig.txt + 0xBA0, snap["skill_count"])
    machine.w32(rig.txt + 0xB6C, snap["span_count"])
    machine.w32(rig.txt + 0xB98, rig.rows)
    for i, word in enumerate(snap["words"]):
        machine.mu.mem_write(rig.rows + i * STRIDE + 0x48, (word & 0xFFFF).to_bytes(2, "little"))
    machine.w32(rig.target + 4, rig.owner)
    machine.w32(rig.target + 0xC4, snap["flags"])
    target = rig.target if snap["has_target"] else 0
    answer = machine.call(FUNC, snap["skill"] & 0xFFFFFFFF, snap["arg2"],
                          ecx=rig.selfp, edx=target, limit=LIMIT, require_return=True)
    flags = int.from_bytes(machine.mu.mem_read(rig.target + 0xC4, 4), "little")
    return answer & 0xFFFFFFFF, flags, list(rig.calls)


def signed16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def signed32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def model(case, flag_bit=0x40, use_rewrite=True, span_positive=True):
    calls = []
    flags = case["flags"]
    skill = signed32(case["skill"])
    if skill < 0 or skill >= case["skill_count"]:
        return 0, flags, calls
    word = signed16(case["words"][skill])
    if (span_positive and word <= 0) or word >= case["span_count"]:
        return 0, flags, calls
    if case["has_target"]:
        flags |= flag_bit
        pushed = "owner"
    else:
        pushed = 0xFFFFFFFF
    calls.append(("span", pushed, 0, "skill"))
    rewritten = case["skill"]
    if use_rewrite and case["rewrite"] is not None:
        rewritten = case["rewrite"]
    calls.append(("do", "self", (rewritten + word) & 0xFFFFFFFF,
                  "target" if case["has_target"] else "null",
                  case["skill"] & 0xFFFFFFFF, case["arg2"], 0, 0, 0, 0, 0))
    return 1, flags, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_bit_0x20":
        return model(case, flag_bit=0x20)
    if name == "rewrite_ignored":
        return model(case, use_rewrite=False)
    if name == "nonpositive_allowed":
        return model(case, span_positive=False)
    if name == "always_zero":
        return 0, case["flags"], []
    raise ValueError(name)


MUTATIONS = {
    "flag_bit_0x20": "sets bit 0x20 instead of bit 0x40 on the target",
    "rewrite_ignored": "skill id rewritten by FUN_006510c0 ignored",
    "nonpositive_allowed": "signed word +0x48 of 0 or less still accepted",
    "always_zero": "always answers 0 and records no call",
}

BASE = {"skill": 1, "arg2": 0x55, "has_target": 1, "flags": 0,
        "skill_count": 4, "span_count": 10, "words": [3, 4, 0, 0xFFFF], "rewrite": None}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, has_target=0),
    dict(BASE, skill=0xFFFFFFFF),
    dict(BASE, skill=4),
    dict(BASE, skill=2),
    dict(BASE, skill=3),
    dict(BASE, rewrite=2),
    dict(BASE, flags=1),
    dict(BASE, span_count=4),
    dict(BASE, skill_count=1),
]


def make_case(rng):
    return {
        "skill": rng.choice([0, 1, 2, 3, 4, 0xFFFFFFFF]),
        "arg2": rng.randrange(1 << 16),
        "has_target": rng.choice([0, 1, 1]),
        "flags": rng.choice([0, 1, 0x40]),
        "skill_count": rng.choice([3, 4]),
        "span_count": rng.choice([2, 4, 10]),
        "words": [rng.choice([0, 1, 3, 4, 0xFFFF]) for _ in range(ROWS)],
        "rewrite": rng.choice([None, None, 2, 5]),
    }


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
