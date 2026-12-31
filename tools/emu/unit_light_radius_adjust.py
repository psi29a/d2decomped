# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00460930 (unit_light_radius_adjust) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_light_radius_adjust.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00460930

FUN_00460930 (0x00460930..0x0046099d, 110 bytes) adjusts a unit's light
radius. Fastcall with the unit in ECX and a signed delta in EDX. It does
nothing for a null unit, a unit type other than 0 or 1, or a unit whose
light [unit+0x64] is null. A player (type 0) starts from radius 0xd; a
monster (type 1) starts from the larger of FUN_0063ebd0(unit) and byte
+0x11e of the record FUN_00451fe0(unit +4), and does nothing when that
record is null. The start plus the delta, clamped to 0 when negative, is
given to light_set_radius FUN_004742d0(light, radius). The callees are
stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 659
NAME = "unit_light_radius_adjust"

FUNC = 0x00460930
CLASS_REC = 0x00451FE0
GEAR_LIGHT = 0x0063EBD0
SET_RADIUS = 0x004742D0
PLAYER_BASE = 0xD

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.unit = 0
        self.rec = 0
        self.calls = []
        machine.hook(CLASS_REC, self._rec, 0)
        machine.hook(GEAR_LIGHT, self._gear, 1)
        machine.hook(SET_RADIUS, self._set, 0)

    def _rec(self, e):
        self.calls.append(("record", e.mu.reg_read(emu.UC_X86_REG_ECX)))
        return self.rec if self.case["rec"] else 0

    def _gear(self, e):
        self.calls.append(("gear", e.arg(0) == self.unit))
        return self.case["gear"]

    def _set(self, e):
        self.calls.append(("set", e.mu.reg_read(emu.UC_X86_REG_ECX) == self.case["_light"],
                           e.mu.reg_read(emu.UC_X86_REG_EDX)))
        return 0


def setup(machine):
    global RIG
    RIG = Rig(machine)


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    unit = machine.alloc(0x100) if case["unit"] else 0
    light = machine.alloc(0x40) if case["light"] else 0
    rec = machine.alloc(0x200)
    rig.unit = unit
    rig.rec = rec
    case["_light"] = light
    if unit:
        machine.w32(unit, case["type"])
        machine.w32(unit + 4, case["cls"])
        machine.w32(unit + 0x64, light)
    machine.mu.mem_write(rec + 0x11E, bytes([case["rec_light"]]))
    machine.call(FUNC, ecx=unit, edx=case["delta"] & 0xFFFFFFFF, limit=LIMIT, require_return=True)
    return rig.calls


def model(case, player_base=PLAYER_BASE):
    calls = []
    if not case["unit"] or case["type"] not in (0, 1) or not case["light"]:
        return calls
    if case["type"] == 0:
        base = player_base
    else:
        calls.append(("record", case["cls"]))
        if not case["rec"]:
            return calls
        calls.append(("gear", True))
        base = max(case["gear"] & 0xFF, case["rec_light"])
    radius = s32(base + case["delta"])
    if radius <= 0:
        radius = 0
    calls.append(("set", True, radius))
    return calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "player_base_c":
        return model(case, player_base=0xC)
    if name == "no_clamp":
        out = model(case)
        fixed = []
        for c in out:
            if c[0] == "set" and c[2] == 0:
                base = PLAYER_BASE if case["type"] == 0 else max(case["gear"] & 0xFF, case["rec_light"])
                fixed.append(("set", True, (base + case["delta"]) & 0xFFFFFFFF))
            else:
                fixed.append(c)
        return fixed
    if name == "min_instead_of_max":
        altered = dict(case)
        if case["type"] == 1 and case["rec"]:
            altered["gear"] = min(case["gear"] & 0xFF, case["rec_light"])
            altered["rec_light"] = altered["gear"]
        return model(altered)
    if name == "type_2_allowed":
        altered = dict(case)
        if case["unit"] and case["type"] == 2 and case["light"]:
            altered["type"] = 0
        return model(altered)
    raise ValueError(name)


MUTATIONS = {
    "player_base_c": "player base radius 0xc",
    "no_clamp": "negative radius passed through",
    "min_instead_of_max": "monster takes the smaller light",
    "type_2_allowed": "unit type 2 treated as a player",
}

FIXED_CASES = [
    {"unit": 1, "type": 0, "light": 1, "cls": 5, "rec": 1, "gear": 3, "rec_light": 4, "delta": 2},
    {"unit": 0, "type": 0, "light": 1, "cls": 5, "rec": 1, "gear": 3, "rec_light": 4, "delta": 2},
    {"unit": 1, "type": 2, "light": 1, "cls": 5, "rec": 1, "gear": 3, "rec_light": 4, "delta": 2},
    {"unit": 1, "type": 0, "light": 0, "cls": 5, "rec": 1, "gear": 3, "rec_light": 4, "delta": 2},
    {"unit": 1, "type": 0, "light": 1, "cls": 5, "rec": 1, "gear": 3, "rec_light": 4, "delta": -20},
    {"unit": 1, "type": 0, "light": 1, "cls": 5, "rec": 1, "gear": 3, "rec_light": 4, "delta": -13},
    {"unit": 1, "type": 1, "light": 1, "cls": 5, "rec": 0, "gear": 3, "rec_light": 4, "delta": 2},
    {"unit": 1, "type": 1, "light": 1, "cls": 5, "rec": 1, "gear": 3, "rec_light": 4, "delta": 2},
    {"unit": 1, "type": 1, "light": 1, "cls": 5, "rec": 1, "gear": 9, "rec_light": 4, "delta": -1},
    {"unit": 1, "type": 1, "light": 1, "cls": 7, "rec": 1, "gear": 1, "rec_light": 2, "delta": -5},
    {"unit": 1, "type": 1, "light": 1, "cls": 7, "rec": 1, "gear": 0x105, "rec_light": 2, "delta": 0},
]


def make_case(rng):
    return {"unit": rng.choice([1, 1, 1, 0]), "type": rng.choice([0, 1, 1, 2, 4]),
            "light": rng.choice([1, 1, 0]), "cls": rng.randrange(1 << 32),
            "rec": rng.choice([1, 1, 0]), "gear": rng.choice([0, 1, 3, 9, 0x105, 0xFF]),
            "rec_light": rng.randrange(12), "delta": rng.choice([-30, -13, -5, -1, 0, 1, 4, 0x7FFFFFF0])}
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
