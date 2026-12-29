# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005675e0 (trade_saved_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python trade_saved_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005675e0

FUN_005675e0 (0x005675e0..0x00567616, 57 bytes) is fastcall with the player
unit in ECX and a destination buffer in EDX, plus a stack length (ret 4). It
takes the player data (FUN_006221a0) and its saved record pointer at +0x5c.
With no record, or when the length is less than the record's size dword
(signed), it returns 0. Otherwise it copies the size bytes from the record's
pointer at +4 to EDX with FUN_006829c0 and returns the size.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000

FUNC = 0x005675E0
PLAYER_DATA = 0x006221A0
FILL = 0xCC


class Rig:
    def __init__(self, machine, pdata, unit):
        self.reset(pdata, unit)
        machine.hook(PLAYER_DATA, self._on_pd, 1)

    def reset(self, pdata, unit):
        self.calls = []
        self.pdata = pdata
        self.unit = unit

    def _on_pd(self, e):
        self.calls.append(e.arg(0) == self.unit)
        return self.pdata


def run_case(machine, case):
    unit = machine.alloc(0x20)
    pdata = machine.alloc(0x60)
    src = machine.put(bytes(case["data"]))
    if case["record"]:
        rec = machine.alloc(8)
        machine.w32(rec, case["size"] & 0xFFFFFFFF)
        machine.w32(rec + 4, src)
        machine.w32(pdata + 0x5C, rec)
    dst = machine.alloc(0x80)
    machine.mu.mem_write(dst, bytes([FILL]) * 0x80)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, pdata, unit)
        machine._oracle_rig = rig
    else:
        rig.reset(pdata, unit)
    eax = machine.call(FUNC, case["length"] & 0xFFFFFFFF, ecx=unit, edx=dst, limit=LIMIT, require_return=True)
    return eax, rig.calls, list(machine.read(dst, 0x40))


def model(case, strict=False, ret_len=False):
    size = case["size"]
    if size >= 0x80000000:
        size -= 1 << 32
    length = case["length"]
    if length >= 0x80000000:
        length -= 1 << 32
    ok = case["record"] and (length > size if strict else length >= size)
    out = [FILL] * 0x40
    if ok:
        for i, b in enumerate(case["data"][:size]):
            out[i] = b
        return (length if ret_len else size) & 0xFFFFFFFF, [True], out
    return 0, [True], out


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "strict_fit":
        return model(case, strict=True)
    if name == "return_length":
        return model(case, ret_len=True)
    if name == "always_copy":
        c = dict(case)
        c["length"] = 0x7FFFFFFF
        c["record"] = True
        return model(c)
    raise ValueError(name)


MUTATIONS = {
    "strict_fit": "equal length rejected",
    "return_length": "returns the length instead of the size",
    "always_copy": "copies even when the record is missing or too long",
}


def mk(record, size, length, data=None):
    return {"record": record, "size": size, "length": length,
            "data": data if data is not None else [(i * 37 + 11) & 0xFF for i in range(32)]}


FIXED_CASES = [
    mk(False, 4, 10),
    mk(True, 4, 4),
    mk(True, 4, 3),
    mk(True, 4, 5),
    mk(True, 0, 0),
    mk(True, 16, 16),
    mk(True, 16, 15),
    mk(True, 1, 0),
]


def make_case(rng):
    size = rng.randrange(0, 24)
    return mk(rng.random() < 0.85, size, max(0, size + rng.randrange(-2, 4)))

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=548)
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
    print(f"PASS: trade_saved_copy ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
