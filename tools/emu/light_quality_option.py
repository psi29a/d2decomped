# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047cf80 (light_quality_option) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python light_quality_option.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0047cf80

FUN_0047cf80 (0x0047cf80..0x0047cfdd, 94 bytes) applies the Video Options
light quality, ECX the options object whose dword +0x124 is the quality. It
first calls FUN_004150e0(0x6cc8b8, 0x6d73a8, 0, quality). Then quality 0
calls FUN_004f5220(1) and tail-jumps to FUN_004ccf20 with ECX 0; quality 1
calls FUN_004f5220(0) and tail-jumps to FUN_004ccf20 with ECX 0; quality 2
calls FUN_004f5220(0) and tail-jumps to FUN_004ccf20 with ECX 1; any other
quality returns. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x0047CF80
LOG = 0x004150E0
SET_QUALITY = 0x004F5220
SET_LOW = 0x004CCF20

CALLS = []


def on_log(e):
    CALLS.append(("log", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
    return 0


def on_quality(e):
    CALLS.append(("quality", e.arg(0)))
    return 0


def on_low(e):
    CALLS.append(("low", e.mu.reg_read(UC_X86_REG_ECX)))
    return 0


def setup(machine):
    machine.hook(LOG, on_log, 4)
    machine.hook(SET_QUALITY, on_quality, 1)
    machine.hook(SET_LOW, on_low, 0)


def run_case(machine, case):
    CALLS.clear()
    obj = machine.alloc(0x130)
    machine.w32(obj + 0x124, case["q"])
    machine.call(FUNC, ecx=obj, limit=LIMIT, require_return=True)
    return list(CALLS)


def model(case, two_ecx=1, zero_arg=1):
    q = case["q"]
    calls = [("log", 0x6CC8B8, 0x6D73A8, 0, q)]
    if q == 0:
        calls += [("quality", zero_arg), ("low", 0)]
    elif q == 1:
        calls += [("quality", 0), ("low", 0)]
    elif q == 2:
        calls += [("quality", 0), ("low", two_ecx)]
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "two_ecx_0":
        return model(case, two_ecx=0)
    if name == "zero_arg_0":
        return model(case, zero_arg=0)
    if name == "quality_3_like_2":
        calls = model(case)
        if case["q"] == 3:
            calls += [("quality", 0), ("low", 1)]
        return calls
    if name == "one_ecx_1":
        calls = model(case)
        if case["q"] == 1:
            calls[-1] = ("low", 1)
        return calls
    raise ValueError(name)


MUTATIONS = {
    "two_ecx_0": "quality 2 leaves ECX 0",
    "zero_arg_0": "quality 0 calls FUN_004f5220(0)",
    "quality_3_like_2": "quality 3 handled like 2",
    "one_ecx_1": "quality 1 tail-jumps with ECX 1",
}

FIXED_CASES = [{"q": 0}, {"q": 1}, {"q": 2}, {"q": 3}, {"q": 0xFFFFFFFF}, {"q": 0x80000000}]


def make_case(rng):
    return {"q": rng.choice([0, 1, 2, 3, 4, rng.randrange(1 << 32)])}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=619)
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
        case["_actual"] = actual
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
    print(f"PASS: light_quality_option ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
