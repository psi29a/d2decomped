# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00588600 (a5q2_spawn_prisoners) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a5q2_spawn_prisoners.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00588600

FUN_00588600 (0x00588600..0x00588691, 146 bytes) spawns the prisoners of
act 5 quest 2, fastcall ECX quest record, EDX object, one stack word the
group, ret 4. It answers the number spawned. It answers 0 when the record
is null or record byte +9 is 0. It tries up to 25 times to place a unit
with FUN_005b2f20(ECX game [record+4], EDX [object+8], [object+0x14],
[object+0x18], 0x216, 1, 5, 0). Each placed unit gets flags 0x3000000 in
+0xc4, its id [unit+0xc] is stored at data [record+0x18] + 0xb0 +
4 * (spawned + 5 * group), and FUN_005436b0(game, unit, 0x20) is called.
It stops after 5 units. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 20000
SEED = 735
NAME = "a5q2_spawn_prisoners"

FUNC = 0x00588600
PLACE = 0x005B2F20
BIND = 0x005436B0
SLOTS = 20


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.record = machine.alloc(0x20)
        self.game = machine.alloc(0x20)
        self.obj = machine.alloc(0x20)
        self.data = machine.alloc(0x200)
        self.units = [machine.alloc(0x100) for _ in range(6)]
        machine.w32(self.record + 4, self.game)
        machine.w32(self.record + 0x18, self.data)
        self.tries = 0
        self.made = 0
        machine.hook(PLACE, self._place, 6)
        machine.hook(BIND, self._bind, 1)

    def reset(self, case):
        self.case = case
        self.calls = []
        self.tries = 0
        self.made = 0

    def _place(self, e):
        self.calls.append(("place", e.mu.reg_read(UC_X86_REG_ECX) == self.game,
                           e.mu.reg_read(UC_X86_REG_EDX) == self.case["ox"],
                           e.arg(0) == self.case["x"], e.arg(1) == self.case["y"],
                           e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
        ok = self.case["pattern"][self.tries % len(self.case["pattern"])]
        self.tries += 1
        if not ok:
            return 0
        unit = self.units[self.made % len(self.units)]
        self.made += 1
        return unit

    def _bind(self, e):
        unit = e.mu.reg_read(UC_X86_REG_EDX)
        idx = self.units.index(unit) if unit in self.units else ("unknown", unit)
        self.calls.append(("bind", e.mu.reg_read(UC_X86_REG_ECX) == self.game, idx, e.arg(0)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def unit_index(rig, addr):
    return rig.units.index(addr) if addr in rig.units else -1


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    m = machine
    m.mu.mem_write(rig.record + 9, bytes([case["open"]]))
    m.w32(rig.obj + 8, case["ox"])
    m.w32(rig.obj + 0x14, case["x"])
    m.w32(rig.obj + 0x18, case["y"])
    for u in rig.units:
        m.w32(u + 0xC, 0x1000 + rig.units.index(u))
        m.w32(u + 0xC4, 0x11)
    for i in range(SLOTS):
        m.w32(rig.data + 0xB0 + 4 * i, 0xEEEEEEEE)
    record = rig.record if case["record"] else 0
    answer = m.call(FUNC, case["group"], ecx=record, edx=rig.obj, limit=LIMIT, require_return=True)
    stored = [m.r32(rig.data + 0xB0 + 4 * i) for i in range(SLOTS)]
    flags = [m.r32(u + 0xC4) for u in rig.units]
    calls = []
    for c in rig.calls:
        calls.append(c)
    return answer, stored, flags, calls


def model(case, limit=5, tries=25, stride=5):
    calls = []
    stored = [0xEEEEEEEE] * SLOTS
    flags = [0x11] * 6
    if not case["record"] or case["open"] == 0:
        return 0, stored, flags, calls
    made = 0
    attempt = 0
    while attempt < tries and made < limit:
        calls.append(("place", True, True, True, True, 0x216, 1, 5, 0))
        if case["pattern"][attempt % len(case["pattern"])]:
            idx = made % 6
            flags[idx] |= 0x3000000
            slot = made + stride * case["group"]
            if 0 <= slot < SLOTS:
                stored[slot] = 0x1000 + idx
            calls.append(("bind", True, idx, 0x20))
            made += 1
        attempt += 1
    return made, stored, flags, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "limit_4":
        return model(case, limit=4)
    if name == "tries_24":
        return model(case, tries=24)
    if name == "stride_4":
        return model(case, stride=4)
    if name == "closed_ignored":
        return model(dict(case, open=1, record=True))
    raise ValueError(name)


MUTATIONS = {
    "limit_4": "stops after 4 prisoners instead of 5",
    "tries_24": "24 tries instead of 25",
    "stride_4": "group stride 4 instead of 5",
    "closed_ignored": "closed or null record still spawns",
}

BASE = {"record": True, "open": 1, "group": 0, "ox": 0x55, "x": 10, "y": 20, "pattern": [1]}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, group=1),
    dict(BASE, group=2),
    dict(BASE, pattern=[0]),
    dict(BASE, pattern=[0, 1]),
    dict(BASE, pattern=[0, 0, 0, 0, 1], group=1),
    dict(BASE, record=False),
    dict(BASE, open=0),
    dict(BASE, pattern=[1, 1, 1, 1, 1, 1], group=3),
]


def make_case(rng):
    return {"record": rng.random() < 0.9, "open": rng.choice([0, 1, 1, 1]), "group": rng.randrange(3),
            "ox": 0x55, "x": 10, "y": 20,
            "pattern": [rng.choice([0, 1]) for _ in range(rng.randrange(1, 5))]}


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
