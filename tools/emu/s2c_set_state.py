# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0045ede0 (s2c_set_state) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python s2c_set_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0045ede0

FUN_0045ede0 (0x0045ede0..0x0045ee10, 49 bytes) is the S->C 0xa7 handler
(set a state without a stat list), with the packet in ECX. It looks the unit
up with client_unit_find (FUN_00463990), ECX = the dword at packet +2 and
EDX = the byte at packet +1. When the unit is found it calls FUN_004d9b20
and then tail-jumps to FUN_004d9e60, each with ECX = the unit and EDX = the
byte at packet +6. When the unit is not found it returns 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x0045EDE0
UNIT_FIND = 0x00463990
FIRST = 0x004D9B20
SECOND = 0x004D9E60


class Rig:
    def __init__(self, machine, unit, r1, r2):
        self.reset(unit, r1, r2)
        machine.hook(UNIT_FIND, self._on_find, 0)
        machine.hook(FIRST, self._on_first, 0)
        machine.hook(SECOND, self._on_second, 0)

    def reset(self, unit, r1, r2):
        self.calls = []
        self.unit = unit
        self.r1 = r1
        self.r2 = r2

    def _on_find(self, e):
        self.calls.append(("find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.unit

    def _on_first(self, e):
        self.calls.append(("first", "unit" if e.mu.reg_read(UC_X86_REG_ECX) == self.unit else e.ecx, e.mu.reg_read(UC_X86_REG_EDX)))
        return self.r1

    def _on_second(self, e):
        self.calls.append(("second", "unit" if e.mu.reg_read(UC_X86_REG_ECX) == self.unit else e.ecx, e.mu.reg_read(UC_X86_REG_EDX)))
        return self.r2


def run_case(machine, case):
    pkt = machine.alloc(0x10)
    unit = machine.alloc(0x100) if case["found"] else 0
    blob = bytearray(rng_bytes(case))
    machine.mu.mem_write(pkt, bytes(blob))
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, unit, case["r1"], case["r2"])
        machine._oracle_rig = rig
    else:
        rig.reset(unit, case["r1"], case["r2"])
    eax = machine.call(FUNC, ecx=pkt, limit=LIMIT, require_return=True)
    return eax, rig.calls


def rng_bytes(case):
    b = bytearray(case["fill"])
    b[1] = case["type"]
    b[2:6] = case["id"].to_bytes(4, "little")
    b[6] = case["state"]
    return b


def model(case, order=("first", "second"), state_off=6, id_off=2):
    b = rng_bytes(case)
    uid = int.from_bytes(bytes(b[id_off:id_off + 4]), "little")
    calls = [("find", uid, b[1])]
    if not case["found"]:
        return 0, calls
    st = b[state_off]
    rets = {"first": case["r1"], "second": case["r2"]}
    for step in order:
        calls.append((step, "unit", st))
    return rets[order[-1]], calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "swapped_order":
        return model(case, order=("second", "first"))
    if name == "skip_second":
        return model(case, order=("first",))
    if name == "state_at_5":
        return model(case, state_off=5)
    if name == "id_at_1":
        return model(case, id_off=1)
    if name == "call_when_missing":
        if case["found"]:
            return model(case)
        ret, calls = model(dict(case, found=True))
        return 0, calls
    raise ValueError(name)


MUTATIONS = {
    "swapped_order": "the two state calls made in the opposite order",
    "skip_second": "tail call to the second state function dropped",
    "state_at_5": "state byte read at packet +5 instead of +6",
    "id_at_1": "unit id read at packet +1 instead of +2",
    "call_when_missing": "state calls made even when the unit is not found",
}

FIXED_CASES = [
    {"found": True, "type": 1, "id": 0x12345678, "state": 0x2A, "fill": [0x11] * 8, "r1": 5, "r2": 9},
    {"found": False, "type": 0, "id": 0xAABBCCDD, "state": 0x03, "fill": [0x22] * 8, "r1": 5, "r2": 9},
    {"found": True, "type": 0xFF, "id": 0, "state": 0xFF, "fill": [0x00] * 8, "r1": 0, "r2": 0xFFFFFFFF},
    {"found": True, "type": 2, "id": 7, "state": 0, "fill": [0x7E] * 8, "r1": 1, "r2": 2},
]


def make_case(rng):
    return {
        "found": rng.random() < 0.7,
        "type": rng.randrange(256),
        "id": rng.randrange(1 << 32),
        "state": rng.randrange(256),
        "fill": [rng.randrange(256) for _ in range(8)],
        "r1": rng.randrange(1 << 32),
        "r2": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=528)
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
    print(f"PASS: s2c_set_state ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
