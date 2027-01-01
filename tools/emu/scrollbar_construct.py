# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005084f0 (scrollbar_construct) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scrollbar_construct.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005084f0

FUN_005084f0 (0x005084f0..0x0050859b, 171 bytes) builds a scrollbar
control. ECX and EDX are stored, and four stack words (ret 0x10) are
stored too. It allocates 0x60 bytes with FUN_0040b380 and clears them
with memset. It stores 5 at +0, ors the flags at 0x6ce268 and 0x6ce270
into +8, stores stack argument 3 at +4, ECX at +0xc, EDX at +0x10, stack
argument 1 at +0x14, stack argument 2 at +0x18, 0x508370 at +0x1c,
0x508120 at +0x24, 0x508310 at +0x28, and stack argument 4 at +0x34.
Dwords +0x2c, +0x30, +0x3c, +0x40, +0x44, +0x48, +0x4c, +0x50, +0x54 and
+0x5c are zero. It calls FUN_004f9210 with the new control and returns
the control. Allocation, memset and the register call are stubbed and
recorded with pointer labels.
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
SEED = 784
NAME = "scrollbar_construct"

FUNC = 0x005084F0
ALLOC = 0x0040B380
MEMSET = 0x00681EF0
LINK = 0x004F9210
FLAG_A = 0x006CE268
FLAG_B = 0x006CE270
SIZE = 0x60


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.obj = machine.alloc(SIZE)
        self.calls = []
        machine.hook(ALLOC, self._alloc, 2)
        machine.hook(MEMSET, self._memset, 0)
        machine.hook(LINK, self._link, 1)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.obj:
            return "control"
        return "other"

    def _alloc(self, e):
        self.calls.append(("alloc", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return self.obj

    def _memset(self, e):
        self.calls.append(("memset", self.label(e.arg(0)), e.arg(1), e.arg(2)))
        self.machine.mu.mem_write(e.arg(0), bytes([e.arg(1) & 0xFF]) * e.arg(2))
        return e.arg(0)

    def _link(self, e):
        self.calls.append(("link", self.label(e.arg(0))))
        return 1


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(FLAG_A, snap["fa"])
    machine.w32(FLAG_B, snap["fb"])
    machine.mu.mem_write(rig.obj, b"\xCC" * SIZE)
    answer = machine.call(FUNC, snap["a1"], snap["a2"], snap["a3"], snap["a4"],
                          ecx=snap["ecx"], edx=snap["edx"], limit=LIMIT, require_return=True)
    raw = bytes(machine.mu.mem_read(rig.obj, SIZE))
    words = [int.from_bytes(raw[i:i + 4], "little") for i in range(0, SIZE, 4)]
    return rig.label(answer), words, list(rig.calls)


def model(case, kind=5, link=True):
    words = [0] * (SIZE // 4)
    words[0] = kind
    words[2] = (case["fa"] | case["fb"]) & 0xFFFFFFFF
    words[1] = case["a3"]
    words[3] = case["ecx"]
    words[4] = case["edx"]
    words[5] = case["a1"]
    words[6] = case["a2"]
    words[7] = 0x508370
    words[9] = 0x508120
    words[10] = 0x508310
    words[13] = case["a4"]
    calls = [
        ("alloc", 0x60, 0x6DD0A8, 0x1C, 0),
        ("memset", "control", 0, 0x60),
    ]
    if link:
        calls.append(("link", "control"))
    return "control", words, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "kind_4":
        return model(case, kind=4)
    if name == "link_skipped":
        return model(case, link=False)
    if name == "flags_not_ored":
        out = model(case)
        words = list(out[1])
        words[2] = case["fa"]
        return out[0], words, out[2]
    if name == "args_swapped":
        swapped = dict(case, a1=case["a2"], a2=case["a1"])
        return model(swapped)
    raise ValueError(name)


MUTATIONS = {
    "kind_4": "control kind 4 stored instead of 5",
    "link_skipped": "FUN_004f9210 not called",
    "flags_not_ored": "second flag dword not ored into +8",
    "args_swapped": "stack arguments 1 and 2 stored swapped",
}

BASE = {"ecx": 0x11, "edx": 0x22, "a1": 0x33, "a2": 0x44, "a3": 0x55, "a4": 0x66, "fa": 0x100, "fb": 0x20}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, fa=0, fb=0),
    dict(BASE, a1=1, a2=2),
    dict(BASE, ecx=0, edx=0),
    dict(BASE, fa=0xFFFFFFFF, fb=1),
]


def make_case(rng):
    return {k: rng.randrange(0, 1 << 16) for k in ("ecx", "edx", "a1", "a2", "a3", "a4", "fa", "fb")}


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
