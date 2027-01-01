# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00598810 (quest_record_construct_q8) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_record_construct_q8.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00598810

FUN_00598810 (0x00598810..0x005988ae, 158 bytes) constructs a quest
record in ECX. It clears 0x3c bytes at +0xa0 with memset, then stores
0x5986b0 at +0xa0, 0x5987b0 at +0xc8, 0x598640 at +0xcc, 0x5987d0 at
+0xd4, 0x738fc8 at +0xdc, byte +0xa = 1, bytes +0xb and +0xc = 0, dword
+0x18 = 0, dword +0xe0 = 8, 0x598770 at +0xe8 and 0x598780 at +0xec. It
allocates 0x84 bytes with FUN_0040b430, using ECX from dword +0x1c of
the game pointer at record +4, EDX 0x84, and stack arguments 0x6e1f2c,
0xac and 0. The result is stored at +0x18. It then tail-jumps to
FUN_00545300 with ECX that allocation, which clears the word at +0x80.
Allocation and memset are stubbed and recorded; the tail clear runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 759
NAME = "quest_record_construct_q8"

FUNC = 0x00598810
MEMSET = 0x00681EF0
ALLOC = 0x0040B430
REC = 0x120
DATA = 0x90


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(REC)
        self.game = machine.alloc(0x40)
        self.heap = machine.alloc(0x20)
        self.data = machine.alloc(DATA)
        self.calls = []
        machine.hook(MEMSET, self._memset, 0)
        machine.hook(ALLOC, self._alloc, 3)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.record:
            return "record"
        if ptr == self.record + 0xA0:
            return "record+a0"
        if ptr == self.game:
            return "game"
        if ptr == self.heap:
            return "heap"
        if ptr == self.data:
            return "data"
        return "other"

    def _memset(self, e):
        self.calls.append(("memset", self.label(e.arg(0)), e.arg(1), e.arg(2)))
        self.machine.mu.mem_write(e.arg(0), bytes([e.arg(1) & 0xFF]) * e.arg(2))
        return e.arg(0)

    def _alloc(self, e):
        from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
        self.calls.append(("alloc", self.label(e.mu.reg_read(UC_X86_REG_ECX)),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1), e.arg(2)))
        return self.data


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.mu.mem_write(rig.record, bytes([snap["fill"]]) * REC)
    machine.w32(rig.record + 4, rig.game)
    machine.w32(rig.game + 0x1C, rig.heap)
    machine.mu.mem_write(rig.data, b"\xDD" * DATA)
    machine.call(FUNC, ecx=rig.record, limit=LIMIT, require_return=True)
    raw = bytes(machine.mu.mem_read(rig.record, REC))
    data = bytes(machine.mu.mem_read(rig.data, DATA))
    return raw.hex(), data.hex(), list(rig.calls)


def model(case, quest=8, clear_word=True):
    raw = bytearray([case["fill"]] * REC)
    raw[4:8] = (RIG.game & 0xFFFFFFFF).to_bytes(4, "little")
    raw[0xA0:0xA0 + 0x3C] = b"\0" * 0x3C

    def w32(off, val):
        raw[off:off + 4] = (val & 0xFFFFFFFF).to_bytes(4, "little")

    w32(0xA0, 0x5986B0)
    w32(0xCC, 0x598640)
    w32(0xC8, 0x5987B0)
    w32(0xD4, 0x5987D0)
    w32(0xDC, 0x738FC8)
    raw[0xA] = 1
    raw[0xC] = 0
    raw[0xB] = 0
    w32(0x18, 0)
    w32(0xE0, quest)
    w32(0xE8, 0x598770)
    w32(0xEC, 0x598780)
    w32(0x18, RIG.data)
    data = bytearray(b"\xDD" * DATA)
    if clear_word:
        data[0x80:0x82] = b"\0\0"
    calls = [
        ("memset", "record+a0", 0, 0x3C),
        ("alloc", "heap", 0x84, 0x6E1F2C, 0xAC, 0),
    ]
    return raw.hex(), data.hex(), calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "quest_7":
        return model(case, quest=7)
    if name == "word_not_cleared":
        return model(case, clear_word=False)
    if name == "byte_a_unchanged":
        raw, data, calls = model(case)
        buf = bytearray.fromhex(raw)
        buf[0xA] = case["fill"]
        return buf.hex(), data, calls
    if name == "alloc_not_stored":
        raw, data, calls = model(case)
        buf = bytearray.fromhex(raw)
        buf[0x18:0x1C] = b"\0\0\0\0"
        return buf.hex(), data, calls
    raise ValueError(name)


MUTATIONS = {
    "quest_7": "dword +0xe0 stored as 7 instead of 8",
    "word_not_cleared": "data word +0x80 not cleared",
    "byte_a_unchanged": "byte +0xa not set to 1",
    "alloc_not_stored": "allocation not stored at +0x18",
}

FIXED_CASES = [{"fill": 0xAA}, {"fill": 0x00}, {"fill": 0x5A}, {"fill": 0xFF}]


def make_case(rng):
    return {"fill": rng.randrange(0, 256)}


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
