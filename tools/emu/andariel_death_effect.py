# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046ba50 (andariel_death_effect) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python andariel_death_effect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046ba50

FUN_0046ba50 (0x0046ba50..0x0046ba89, 58 bytes) is Andariel's client death
effect, the dying unit in ECX, plain ret. It zeroes a 0x5c-byte missile
request on the stack with FUN_00681ef0, sets the request's +0x10 to 0x133
(missile andycontrol0), +0x04 and +0x08 to the unit, and +0x30 to 1, then
passes the request in ECX to FUN_004cd540.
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

FUNC = 0x0046BA50
SPAWN = 0x004CD540
SIZE = 0x5C


class Rig:
    def __init__(self, machine):
        self.reset()
        machine.hook(SPAWN, self._on_spawn, 0)

    def reset(self):
        self.recs = []

    def _on_spawn(self, e):
        p = e.mu.reg_read(UC_X86_REG_ECX)
        self.recs.append(list(machine_read(e, p)))
        return 0


def machine_read(e, p):
    return e.read(p, SIZE)


def run_case(machine, case):
    unit = machine.alloc(0x20)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine)
        machine._oracle_rig = rig
    else:
        rig.reset()
    machine.call(FUNC, ecx=unit, limit=LIMIT, require_return=True)
    out = []
    for rec in rig.recs:
        words = []
        for off in range(0, SIZE, 4):
            v = int.from_bytes(bytes(rec[off:off + 4]), "little")
            words.append("unit" if v == unit and off in (4, 8) else v)
        out.append(words)
    return out


def model(case, missile=0x133, flag=1, both=True, zero=True):
    words = [0 if zero else 0xFFFFFFFF] * (SIZE // 4)
    words[0x10 // 4] = missile
    words[1] = "unit"
    words[2] = "unit" if both else 0
    words[0x30 // 4] = flag
    return [words]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "missile_134":
        return model(case, missile=0x134)
    if name == "flag_zero":
        return model(case, flag=0)
    if name == "one_unit":
        return model(case, both=False)
    if name == "not_zeroed":
        return model(case, zero=False)
    raise ValueError(name)


MUTATIONS = {
    "missile_134": "request +0x10 is 0x134",
    "flag_zero": "request +0x30 left 0",
    "one_unit": "request +0x08 not set to the unit",
    "not_zeroed": "request not zeroed first",
}

FIXED_CASES = [{"unit": 1}, {"unit": 2}, {"unit": 3}]


def make_case(rng):
    return {"unit": rng.randrange(1 << 32)}

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=549)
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
    print(f"PASS: andariel_death_effect ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
