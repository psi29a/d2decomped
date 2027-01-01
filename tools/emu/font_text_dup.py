# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005028e0 (font_text_dup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python font_text_dup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005028e0

FUN_005028e0 (0x005028e0..0x00502961, 130 bytes) takes three stack words
(RET 0xc): a UTF-16 text, a length in units and a flag. It allocates an
8-byte record (alloc_checked, D2WinFont.cpp line 0x588). When the flag is
set and the first unit is below 0x100 and _isspace (CRT 0x687006), it
skips that unit and drops the length by one. It allocates 2 * length + 2
bytes (line 0x591), stores the pointer at record +0 and 0 at +4, copies
up to length units with FUN_00526790 and terminates the copy at index
length. It answers the record.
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
SEED = 702
NAME = "font_text_dup"

FUNC = 0x005028E0
ALLOC = 0x0040B380


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.allocs = []
        self.blocks = []
        machine.hook(ALLOC, self._alloc, 2)

    def _alloc(self, engine):
        size = engine.mu.reg_read(UC_X86_REG_ECX)
        block = self.machine.alloc(size + 16)
        self.machine.mu.mem_write(block, bytes([0xEE]) * (size + 16))
        self.allocs.append((size, engine.arg(0), engine.arg(1),
                            engine.mu.reg_read(UC_X86_REG_EDX) == 0x6DC9FC))
        self.blocks.append((block, size))
        return block


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def units_of(machine, addr, count):
    return [machine.r16(addr + 2 * i) for i in range(count)]


def run_case(machine, case):
    rig = RIG
    rig.allocs = []
    rig.blocks = []
    text = machine.alloc(2 * len(case["text"]) + 2)
    for i, unit in enumerate(case["text"]):
        machine.mu.mem_write(text + 2 * i, unit.to_bytes(2, "little"))
    answer = machine.call(FUNC, text, case["length"], case["flag"], limit=LIMIT, require_return=True)
    record, size = rig.blocks[0]
    data = rig.blocks[1][0] if len(rig.blocks) > 1 else 0
    length = case["length"]
    if case["flag"] and case["text"][0] < 0x100 and case["text"][0] in (9, 10, 11, 12, 13, 32):
        length -= 1
    copied = units_of(machine, data, max(length, 0) + 1) if data else []
    stored = machine.r32(record)
    return ("record" if answer == record else answer,
            "data" if data and stored == data else stored,
            machine.r32(record + 4), rig.allocs, copied)


def is_space(unit, spaces=(9, 10, 11, 12, 13, 32)):
    return unit < 0x100 and unit in spaces


def model(case, spaces=(9, 10, 11, 12, 13, 32), skip=True):
    text = list(case["text"])
    length = case["length"]
    allocs = [(8, 0x588, 0, True)]
    if skip and case["flag"] and is_space(text[0], spaces):
        text = text[1:]
        length -= 1
    allocs.append((2 * length + 2, 0x591, 0, True))
    out = []
    stopped = False
    for i in range(length):
        if not stopped and i < len(text) and text[i] != 0:
            out.append(text[i])
        else:
            stopped = True
            out.append(0)
    out.append(0)
    return "record", "data", 0, allocs, out


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "space_includes_a0":
        return model(case, spaces=(9, 10, 11, 12, 13, 32, 0xA0))
    if name == "no_skip":
        return model(case, skip=False)
    if name == "tab_not_space":
        return model(case, spaces=(10, 11, 12, 13, 32))
    if name == "alloc_size_plus_one":
        ok, ptr, zero, allocs, out = model(case)
        size, line, a, b = allocs[1]
        allocs[1] = (size + 2, line, a, b)
        return ok, ptr, zero, allocs, out
    raise ValueError(name)


MUTATIONS = {
    "space_includes_a0": "unit 0xa0 treated as a leading space",
    "no_skip": "leading space kept even with the flag",
    "tab_not_space": "tab not treated as a leading space",
    "alloc_size_plus_one": "copy buffer two bytes larger",
}

FIXED_CASES = [
    {"text": [32, 65, 66, 0], "length": 3, "flag": 1},
    {"text": [32, 65, 66, 0], "length": 3, "flag": 0},
    {"text": [9, 65, 0], "length": 2, "flag": 1},
    {"text": [0xA0, 65, 0], "length": 2, "flag": 1},
    {"text": [13, 66, 67, 68, 0], "length": 4, "flag": 2},
    {"text": [65, 0, 66, 0], "length": 3, "flag": 1},
    {"text": [65, 66], "length": 0, "flag": 0},
    {"text": [0x132, 65, 0], "length": 2, "flag": 1},
    {"text": [66, 67, 68], "length": 2, "flag": 1},
]


def make_case(rng):
    pool = [32, 9, 10, 13, 0xA0, 65, 66, 0x132, 0x2026, 0]
    text = [rng.choice(pool[:9]) for _ in range(6)] + [0]
    return {"text": text, "length": rng.randrange(1, 6), "flag": rng.choice([0, 1, 2])}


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
