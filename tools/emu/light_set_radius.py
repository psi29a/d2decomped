# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004742d0 (light_set_radius) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python light_set_radius.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004742d0

FUN_004742d0 (0x004742d0..0x00474348, 121 bytes) sets a light's radius:
fastcall light ECX, radius EDX. A radius of 0 or less (signed) changes
nothing. A larger radius is capped at 0x12 and stored as radius * 8 in both
+0x18 and +0x1c. A kind-2 light (+0xc == 2) also clears +0x2c and, when
+0x30 is non-null, frees it with FUN_0040b3c0(ECX +0x30, EDX 0x6d6f10,
0x14a, 0) and clears +0x30. The free is stubbed and recorded.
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
SEED = 684
NAME = "light_set_radius"

FUNC = 0x004742D0
FREE = 0x0040B3C0
CAP = 0x12

STATE = {}
CALLS = []


def on_free(e):
    CALLS.append(("free", e.mu.reg_read(UC_X86_REG_ECX) == STATE["buf"],
                  e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
    return 0


def setup(machine):
    machine.hook(FREE, on_free, 2)


def run_case(machine, case):
    CALLS.clear()
    light = machine.alloc(0x40) if case["light"] else 0
    buf = machine.alloc(0x10) if case["buf"] else 0
    if light:
        machine.w32(light + 0xC, case["kind"])
        machine.w32(light + 0x18, 0xEEEEEEEE)
        machine.w32(light + 0x1C, 0xEEEEEEEE)
        machine.w32(light + 0x2C, 0xEEEEEEEE)
        machine.w32(light + 0x30, buf)
    STATE["buf"] = buf
    machine.call(FUNC, ecx=light, edx=case["radius"], limit=LIMIT, require_return=True)
    if not light:
        return None, list(CALLS)
    fields = tuple(machine.r32(light + off) for off in (0x18, 0x1C, 0x2C))
    pointer = machine.r32(light + 0x30)
    return (fields, "original buffer" if buf != 0 and pointer == buf else pointer), list(CALLS)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def model(case, cap=CAP, kind2=2, scale=8):
    radius = s32(case["radius"])
    if not case["light"]:
        return None, []
    fields = [0xEEEEEEEE, 0xEEEEEEEE, 0xEEEEEEEE, "original buffer" if case["buf"] else 0]
    calls = []
    if radius > 0:
        r = min(radius, cap)
        fields[0] = fields[1] = (r * scale) & 0xFFFFFFFF
        if case["kind"] == kind2:
            fields[2] = 0
            if case["buf"]:
                calls.append(("free", True, 0x6D6F10, 0x14A, 0))
            fields[3] = 0
    return (tuple(fields[:3]), fields[3]), calls




def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "cap_0x11":
        return model(case, cap=0x11)
    if name == "kind_3":
        return model(case, kind2=3)
    if name == "scale_4":
        return model(case, scale=4)
    if name == "zero_radius_applied":
        altered = dict(case)
        if s32(case["radius"]) == 0:
            altered["radius"] = 1
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "cap_0x11": "radius capped at 0x11 instead of 0x12",
    "kind_3": "kind 3 lights freed instead of kind 2",
    "scale_4": "radius stored times 4 instead of times 8",
    "zero_radius_applied": "radius 0 treated as 1",
}

FIXED_CASES = [
    {"light": True, "buf": True, "kind": 2, "radius": 1},
    {"light": True, "buf": False, "kind": 2, "radius": 5},
    {"light": True, "buf": True, "kind": 1, "radius": 5},
    {"light": True, "buf": True, "kind": 2, "radius": 0x12},
    {"light": True, "buf": True, "kind": 2, "radius": 0x13},
    {"light": True, "buf": True, "kind": 2, "radius": 0x11},
    {"light": True, "buf": True, "kind": 2, "radius": 0},
    {"light": True, "buf": True, "kind": 2, "radius": 0xFFFFFFFF},
    {"light": False, "buf": False, "kind": 2, "radius": 0},
    {"light": False, "buf": False, "kind": 2, "radius": 0x80000000},
    {"light": True, "buf": True, "kind": 3, "radius": 3},
]


def make_case(rng):
    return {"light": rng.random() < 0.9, "buf": rng.random() < 0.6, "kind": rng.choice([0, 1, 2, 2, 3]),
            "radius": rng.choice([0, 1, 0x11, 0x12, 0x13, 0xFFFFFFFF, 0x80000000, rng.randrange(1 << 32)])}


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
