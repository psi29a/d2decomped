# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047d230 (gamma_option_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gamma_option_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0047d230

FUN_0047d230 (0x0047d230..0x0047d2a5, 118 bytes) loads the Video Options
gamma, ECX the options object. It reads the saved gamma with
FUN_00414f10(0x6cc8b8, 0x6d73d4, 0, &value), the value starting at 0x9b
(155), turns it into a slider position with FUN_0047cc90(EAX value, ECX 0xff,
EDX 0x37, object) and stores that at object +0x124. When FUN_004f5260()
says the renderer has gamma, it turns the position back into a gamma with
FUN_0047cd00(EAX 0xff, ECX 0x37, EDX object), saves it with
FUN_004150e0(0x6cc8b8, 0x6d73d4, 0, gamma) and applies it with
FUN_004776c0(ECX gamma). The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 681
NAME = "gamma_option_load"

FUNC = 0x0047D230
READ = 0x00414F10
TO_POSITION = 0x0047CC90
HAS_GAMMA = 0x004F5260
TO_GAMMA = 0x0047CD00
WRITE = 0x004150E0
APPLY = 0x004776C0
SECTION = 0x006CC8B8
KEY = 0x006D73D4
DEFAULT = 0x9B

STATE = {}
CALLS = []


def reg(e, r):
    return e.mu.reg_read(r)


def on_read(e):
    out = e.arg(3)
    CALLS.append(("read", e.arg(0), e.arg(1), e.arg(2), e.r32(out)))
    if STATE["read_ok"]:
        e.w32(out, STATE["saved"])
    return STATE["read_ok"]


def on_position(e):
    CALLS.append(("position", reg(e, UC_X86_REG_EAX), reg(e, UC_X86_REG_ECX), reg(e, UC_X86_REG_EDX),
                  e.arg(0) == STATE["obj"]))
    return STATE["position"]


def on_has(e):
    CALLS.append(("has",))
    return STATE["has"]


def on_gamma(e):
    CALLS.append(("gamma", reg(e, UC_X86_REG_EAX), reg(e, UC_X86_REG_ECX),
                  reg(e, UC_X86_REG_EDX) == STATE["obj"]))
    return STATE["gamma"]


def on_write(e):
    CALLS.append(("write", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
    return 1


def on_apply(e):
    CALLS.append(("apply", reg(e, UC_X86_REG_ECX)))
    return 0


def setup(machine):
    machine.hook(READ, on_read, 4)
    machine.hook(TO_POSITION, on_position, 1)
    machine.hook(HAS_GAMMA, on_has, 0)
    machine.hook(TO_GAMMA, on_gamma, 0)
    machine.hook(WRITE, on_write, 4)
    machine.hook(APPLY, on_apply, 0)


def run_case(machine, case):
    CALLS.clear()
    obj = machine.alloc(0x130)
    machine.w32(obj + 0x124, 0xEEEEEEEE)
    STATE.update(obj=obj, read_ok=case["read_ok"], saved=case["saved"], position=case["position"],
                 has=case["has"], gamma=case["gamma"])
    machine.call(FUNC, ecx=obj, limit=LIMIT, require_return=True)
    return machine.r32(obj + 0x124), list(CALLS)


def model(case, default=DEFAULT, high=0xFF, low=0x37, apply=True):
    value = case["saved"] if case["read_ok"] else default
    calls = [("read", SECTION, KEY, 0, default),
             ("position", value, high, low, True),
             ("has",)]
    if case["has"]:
        calls.append(("gamma", high, low, True))
        calls.append(("write", SECTION, KEY, 0, case["gamma"]))
        if apply:
            calls.append(("apply", case["gamma"]))
    return case["position"], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "default_100":
        return model(case, default=100)
    if name == "bounds_swapped":
        return model(case, high=0x37, low=0xFF)
    if name == "no_apply":
        return model(case, apply=False)
    if name == "always_has":
        return model(dict(case, has=1))
    raise ValueError(name)


MUTATIONS = {
    "default_100": "default gamma 100 instead of 155",
    "bounds_swapped": "slider bounds 0x37 and 0xff swapped",
    "no_apply": "renderer gamma not applied",
    "always_has": "gamma applied even when the renderer has none",
}

FIXED_CASES = [
    {"read_ok": 1, "saved": 200, "position": 14, "has": 1, "gamma": 201},
    {"read_ok": 1, "saved": 200, "position": 14, "has": 0, "gamma": 201},
    {"read_ok": 0, "saved": 200, "position": 10, "has": 1, "gamma": 155},
    {"read_ok": 0, "saved": 200, "position": 10, "has": 0, "gamma": 155},
    {"read_ok": 1, "saved": 55, "position": 0, "has": 1, "gamma": 55},
    {"read_ok": 1, "saved": 255, "position": 20, "has": 1, "gamma": 255},
]


def make_case(rng):
    return {"read_ok": rng.randrange(2), "saved": rng.randrange(0, 300), "position": rng.randrange(0, 21),
            "has": rng.randrange(2), "gamma": rng.randrange(0, 300)}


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
