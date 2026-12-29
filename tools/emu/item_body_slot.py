# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0062fdf0 (item_body_slot) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_body_slot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0062fdf0

FUN_0062fdf0 (0x0062fdf0..0x0062fe5e, 111 bytes) answers the body slot of
an item's type. Stdcall with the item (ret 4). It answers 0 for a null
item or a unit whose type is not 4. It asks FUN_0062ea80(item, &a, &b) for
the ItemTypes bytes +0xa and +0xb and answers 0 when both are 0. Otherwise
the type index FUN_0062b400(item) must be >= 0 and below the ItemTypes
count [[0x744304]+0xbfc], and the row [[0x744304]+0xbf8] + index * 0xe4
must be non-null; the answer is the row's byte +9. The callees are stubbed
and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 666
NAME = "item_body_slot"

FUNC = 0x0062FDF0
TYPE_BYTES = 0x0062EA80
ITEM_TYPE = 0x0062B400
TABLES = 0x00744304
STRIDE = 0xE4

RIG = None


class Rig:
    def __init__(self, machine):
        self.case = None
        self.item = 0
        self.calls = []
        machine.hook(TYPE_BYTES, self._bytes, 3)
        machine.hook(ITEM_TYPE, self._type, 1)

    def _bytes(self, e):
        self.calls.append(("bytes", e.arg(0) == self.item))
        e.mu.mem_write(e.arg(1), bytes([self.case["a"]]))
        e.mu.mem_write(e.arg(2), bytes([self.case["b"]]))
        return 0

    def _type(self, e):
        self.calls.append(("type", e.arg(0) == self.item))
        return self.case["index"] & 0xFFFFFFFF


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
    item = machine.alloc(0x40) if case["item"] else 0
    rig.item = item
    if item:
        machine.w32(item, case["kind"])
    tables = machine.alloc(0xD00)
    rows = machine.alloc(STRIDE * 6)
    machine.w32(TABLES, tables)
    machine.w32(tables + 0xBFC, case["count"])
    machine.w32(tables + 0xBF8, case["base"] if case["null_rows"] else rows)
    for i in range(6):
        machine.mu.mem_write(rows + i * STRIDE + 9, bytes([0x40 + i]))
    ret = machine.call(FUNC, item, limit=LIMIT, require_return=True)
    return ret & 0xFFFFFFFF, rig.calls


def model(case, stride=STRIDE):
    calls = []
    if not case["item"] or case["kind"] != 4:
        return 0, calls
    calls.append(("bytes", True))
    if case["a"] == 0 and case["b"] == 0:
        return 0, calls
    calls.append(("type", True))
    index = s32(case["index"])
    if index < 0 or index >= s32(case["count"]):
        return 0, calls
    if case["null_rows"] and (case["base"] + index * stride) & 0xFFFFFFFF == 0:
        return 0, calls
    if case["null_rows"]:
        return None, calls
    return 0x40 + index, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "either_byte_zero_fails":
        out = model(case)
        if case["item"] and case["kind"] == 4 and (case["a"] == 0) != (case["b"] == 0):
            return 0, [("bytes", True)]
        return out
    if name == "kind_3":
        altered = dict(case)
        if altered["kind"] == 3:
            altered["kind"] = 4
        return model(altered)
    if name == "negative_index_allowed":
        altered = dict(case)
        if s32(altered["index"]) < 0:
            altered["index"] = 0
        return model(altered)
    if name == "slot_byte_8":
        out, calls = model(case)
        if out:
            return out - 1, calls
        return out, calls
    raise ValueError(name)


MUTATIONS = {
    "either_byte_zero_fails": "one zero ItemTypes byte rejects the item",
    "kind_3": "unit type 3 accepted",
    "negative_index_allowed": "negative type index accepted",
    "slot_byte_8": "slot read from row byte +8",
}

FIXED_CASES = [
    {"item": 1, "kind": 4, "a": 1, "b": 0, "index": 2, "count": 6, "null_rows": 0, "base": 0},
    {"item": 0, "kind": 4, "a": 1, "b": 0, "index": 2, "count": 6, "null_rows": 0, "base": 0},
    {"item": 1, "kind": 3, "a": 1, "b": 0, "index": 2, "count": 6, "null_rows": 0, "base": 0},
    {"item": 1, "kind": 4, "a": 0, "b": 0, "index": 2, "count": 6, "null_rows": 0, "base": 0},
    {"item": 1, "kind": 4, "a": 0, "b": 1, "index": 0, "count": 6, "null_rows": 0, "base": 0},
    {"item": 1, "kind": 4, "a": 1, "b": 1, "index": -1, "count": 6, "null_rows": 0, "base": 0},
    {"item": 1, "kind": 4, "a": 1, "b": 1, "index": 6, "count": 6, "null_rows": 0, "base": 0},
    {"item": 1, "kind": 4, "a": 1, "b": 1, "index": 5, "count": 6, "null_rows": 0, "base": 0},
    {"item": 1, "kind": 4, "a": 1, "b": 1, "index": 0, "count": 6, "null_rows": 1, "base": 0},
    {"item": 1, "kind": 4, "a": 1, "b": 1, "index": 1, "count": 6, "null_rows": 1, "base": (-STRIDE) & 0xFFFFFFFF},
]


def make_case(rng):
    item = rng.choice([1, 1, 1, 0])
    kind = rng.choice([4, 4, 4, 3, 0])
    a = rng.choice([0, 0, 1, 2])
    b = rng.choice([0, 0, 1])
    index = rng.choice([-1, 0, 1, 2, 5, 6])
    null_rows = rng.choice([0, 0, 0, 1])
    return {"item": item, "kind": kind, "a": a, "b": b, "index": index, "count": 6,
            "null_rows": null_rows,
            "base": ((-STRIDE * index) & 0xFFFFFFFF) if null_rows else 0}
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
