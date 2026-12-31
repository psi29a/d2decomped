# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00472590 (lightning_disable) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python lightning_disable.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00472590

FUN_00472590 (0x00472590..0x0047260c, 125 bytes) switches the weather
lightning, ESI the new state and one stack word, a force flag (ret 4). When
0x7a8a08 is set and ESI is non-zero, 0x7a8a08 is cleared; when 0x7a8a1c is
set and ESI is zero, 0x7a8a1c is cleared. When ESI differs from the current
state 0x7a8a14, or the force flag is set, it resets the slot pool
0x6bcac0(ECX 0x7a8a04) and stores ESI in 0x7a8a14. The pool reset is stubbed
and recorded.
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
SEED = 688
NAME = "lightning_disable"

FUNC = 0x00472590
POOL_RESET = 0x006BCAC0
POOL = 0x007A8A04
FLAG_A = 0x007A8A08
CURRENT = 0x007A8A14
FLAG_B = 0x007A8A1C

CALLS = []


def on_reset(e):
    CALLS.append(("reset", e.mu.reg_read(UC_X86_REG_ECX) == e.r32(POOL)))
    return 0


def setup(machine):
    machine.hook(POOL_RESET, on_reset, 0)


def run_case(machine, case):
    CALLS.clear()
    pool = machine.alloc(0x120)
    machine.w32(pool + 0x114, 0)
    machine.w32(POOL, pool)
    machine.w32(FLAG_A, case["a"])
    machine.w32(FLAG_B, case["b"])
    machine.w32(CURRENT, case["cur"])
    machine.call(FUNC, case["force"], limit=LIMIT, require_return=True, regs={"esi": case["esi"]})
    return (machine.r32(FLAG_A), machine.r32(FLAG_B), machine.r32(CURRENT)), list(CALLS)


def model(case, clear_a=True, clear_b=True, force_used=True):
    a, b, cur, esi = case["a"], case["b"], case["cur"], case["esi"]
    if a != 0 and esi != 0 and clear_a:
        a = 0
    if b != 0 and esi == 0 and clear_b:
        b = 0
    calls = []
    if esi != cur or (case["force"] != 0 and force_used):
        calls.append(("reset", True))
        cur = esi
    return (a, b, cur), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "flag_a_kept":
        return model(case, clear_a=False)
    if name == "flag_b_kept":
        return model(case, clear_b=False)
    if name == "force_ignored":
        return model(case, force_used=False)
    if name == "flag_b_cleared_when_set":
        altered = dict(case)
        altered["esi"] = 0 if case["esi"] != 0 else 1
        b = case["b"]
        if b != 0 and altered["esi"] == 0:
            b = 0
        (a, _, cur), calls = model(case)
        return (a, b, cur), calls
    raise ValueError(name)


MUTATIONS = {
    "flag_a_kept": "0x7a8a08 not cleared when ESI is non-zero",
    "flag_b_kept": "0x7a8a1c not cleared when ESI is zero",
    "force_ignored": "force flag ignored when the state is unchanged",
    "flag_b_cleared_when_set": "0x7a8a1c cleared when ESI is non-zero",
}

FIXED_CASES = [
    {"a": 1, "b": 1, "cur": 0, "esi": 1, "force": 0},
    {"a": 1, "b": 1, "cur": 1, "esi": 0, "force": 0},
    {"a": 1, "b": 1, "cur": 1, "esi": 1, "force": 0},
    {"a": 1, "b": 1, "cur": 1, "esi": 1, "force": 1},
    {"a": 0, "b": 0, "cur": 0, "esi": 0, "force": 0},
    {"a": 5, "b": 7, "cur": 3, "esi": 0, "force": 0},
    {"a": 5, "b": 7, "cur": 0, "esi": 3, "force": 0},
    {"a": 0, "b": 7, "cur": 2, "esi": 2, "force": 2},
]


def make_case(rng):
    return {"a": rng.choice([0, 1, 5]), "b": rng.choice([0, 1, 7]), "cur": rng.randrange(0, 3),
            "esi": rng.randrange(0, 3), "force": rng.choice([0, 0, 1])}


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
