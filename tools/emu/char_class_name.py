# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00437f60 (char_class_name) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python char_class_name.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00437f60

FUN_00437f60 (0x00437f60..0x00438007, 168 bytes) copies a character class
name. EAX is the class and ESI is the destination UTF-16 buffer. Classes
0 through 6 load string ids 0xfab, 0xfaa, 0xfa9, 0xfa8, 0xfa7, 0x2771 and
0x2772. Any other class loads string id 0x1507. It calls FUN_00524a30
with that id in ECX and copies the returned UTF-16 string to ESI with
FUN_005267e0. It returns the destination. The string lookup is stubbed
and recorded; the copy runs.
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
SEED = 774
NAME = "char_class_name"

FUNC = 0x00437F60
LOOKUP = 0x00524A30
IDS = [0xFAB, 0xFAA, 0xFA9, 0xFA8, 0xFA7, 0x2771, 0x2772]


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.dest = machine.alloc(0x40)
        self.text = machine.alloc(0x40)
        self.calls = []
        machine.hook(LOOKUP, self._lookup, 0)

    def reset(self, case):
        self.case = case
        self.calls = []

    def _lookup(self, e):
        sid = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFF
        self.calls.append(("lookup", sid))
        units = [0x41 + (sid & 0xF), 0x30 + (self.case["cls"] & 7), 0]
        blob = b"".join(u.to_bytes(2, "little") for u in units)
        self.machine.mu.mem_write(self.text, blob)
        return self.text


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.mu.mem_write(rig.dest, bytes([0xFF]) * 16)
    answer = machine.call(FUNC, regs={"eax": snap["cls"], "esi": rig.dest},
                          limit=LIMIT, require_return=True)
    raw = bytes(machine.mu.mem_read(rig.dest, 8))
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, 8, 2)]
    label = "dest" if answer == rig.dest else ("null" if answer == 0 else "other")
    return label, units, list(rig.calls)


def string_id(cls, ids=None):
    ids = IDS if ids is None else ids
    if 0 <= cls <= 6:
        return ids[cls]
    return 0x1507


def model(case, ids=None, other=0x1507):
    cls = case["cls"] & 0xFFFFFFFF
    if cls >= 0x80000000:
        cls_s = cls - (1 << 32)
    else:
        cls_s = cls
    sid = string_id(cls_s, ids) if cls_s <= 6 else other
    if cls_s < 0:
        sid = other
    units = [0x41 + (sid & 0xF), 0x30 + (case["cls"] & 7), 0, 0xFFFF]
    return "dest", units, [("lookup", sid)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "ids_reversed":
        return model(case, ids=list(reversed(IDS)))
    if name == "other_id":
        return model(case, other=0x1506)
    if name == "class_7_is_zero":
        ids = IDS
        cls = case["cls"]
        sid = ids[cls] if 0 <= cls <= 7 and cls < len(ids) else 0x1507
        if cls == 7:
            sid = ids[0]
        units = [0x41 + (sid & 0xF), 0x30 + (cls & 7), 0, 0xFFFF]
        return "dest", units, [("lookup", sid)]
    if name == "dest_not_returned":
        label, units, calls = model(case)
        return "other", units, calls
    raise ValueError(name)


MUTATIONS = {
    "ids_reversed": "class string ids reversed",
    "other_id": "unknown class uses string 0x1506",
    "class_7_is_zero": "class 7 uses the class 0 string",
    "dest_not_returned": "destination pointer not returned",
}

FIXED_CASES = [{"cls": c} for c in (0, 1, 2, 3, 4, 5, 6, 7, 8, 0xFFFFFFFF)]


def make_case(rng):
    return {"cls": rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 9, 0xFFFFFFFF, 100])}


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
