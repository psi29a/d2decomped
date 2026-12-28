# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049db10 (text_lines_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python text_lines_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049db10

FUN_0049db10 (0x0049db10..0x0049dbb9, 170 bytes) takes a source text-lines
record in ECX. It allocates a 0x26-byte destination via FUN_0040b380 (tag line
0x9d0), zeroes all 0x26 bytes, duplicates each of the u16([src+0x18]) UTF-16LE
strings via FUN_00526800 (wide_length), FUN_0040b380 (2*len+2 bytes, tag line
0x9d4), and FUN_005267e0 (wide_copy), copies u16([src+0x18]) and u32([src+0x1a]),
and returns the new record pointer.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0049DB10
ALLOC_FN = 0x0040B380
TAG_STR = 0x006DA13C
LIMIT = 20000


class Rig:
    def __init__(self, machine):
        self.allocs = []
        machine.hook(ALLOC_FN, self._on_alloc, 2)

    def reset(self):
        self.allocs = []

    def _on_alloc(self, e):
        size = e.mu.reg_read(UC_X86_REG_ECX)
        tag = e.mu.reg_read(UC_X86_REG_EDX)
        line = e.arg(0)
        flags = e.arg(1)
        ptr = e.alloc(max(size, 4))
        e.mu.mem_write(ptr, bytes([0xCC]) * size)
        self.allocs.append((size, tag, line, flags))
        return ptr


def read_utf16z(machine, ptr):
    out = bytearray()
    off = 0
    while off < 512:
        w = machine.r16(ptr + off)
        if w == 0:
            break
        out.extend(struct.pack("<H", w))
        off += 2
    return out.decode("utf-16-le")


def run_case(machine, rig, case):
    rig.reset()
    src = machine.alloc(0x28)
    for i, text in enumerate(case["lines"]):
        raw = text.encode("utf-16-le") + bytes(2)
        sptr = machine.put(raw)
        machine.w32(src + 4 * i, sptr)
    machine.mu.mem_write(src + 0x18, struct.pack("<HI", len(case["lines"]), case["meta"]))
    dst = machine.call(FUNC, ecx=src, limit=LIMIT, require_return=True)
    out_count = machine.r16(dst + 0x18)
    out_meta = machine.r32(dst + 0x1A)
    out_lines = [read_utf16z(machine, machine.r32(dst + 4 * i)) for i in range(out_count)]
    unused_ptrs = [machine.r32(dst + 4 * i) for i in range(out_count, 6)]
    tail_bytes = machine.read(dst + 0x1E, 8)
    return rig.allocs, out_count, out_meta, out_lines, unused_ptrs, tail_bytes


def predict(case):
    allocs = [(0x26, TAG_STR, 0x9D0, 0)]
    for text in case["lines"]:
        allocs.append((2 * len(text) + 2, TAG_STR, 0x9D4, 0))
    n = len(case["lines"])
    return allocs, n, case["meta"], list(case["lines"]), [0] * (6 - n), bytes(8)


def mutated_predict(name, case):
    allocs, n, meta, lines, unused, tail = predict(case)
    if name == "alloc_no_nul":
        allocs = [allocs[0]] + [(2 * len(t), TAG_STR, 0x9D4, 0) for t in case["lines"]]
    elif name == "skip_meta":
        meta = 0
    elif name == "skip_count":
        n = 0
    elif name == "skip_zero_tail":
        tail = bytes([0xCC]) * 8
    elif name == "skip_lines":
        lines = []
        allocs = [allocs[0]]
    elif name == "wrong_line_tag":
        allocs = [(0x26, TAG_STR, 0x9D1, 0)] + allocs[1:]
    return allocs, n, meta, lines, unused, tail


MUTATIONS = {
    "alloc_no_nul": "line buffer allocates 2*len instead of 2*len+2",
    "skip_meta": "dword at +0x1a not copied",
    "skip_count": "word count at +0x18 not copied",
    "skip_zero_tail": "trailing 8 bytes of 0x26-byte record not zeroed",
    "skip_lines": "string lines not duplicated",
    "wrong_line_tag": "header allocation passes wrong tag line",
}

FIXED_CASES = [
    {"lines": [], "meta": 0x12345678},
    {"lines": [""], "meta": 0},
    {"lines": ["Hello", "Diablo II"], "meta": 0xDEADBEEF},
    {"lines": ["A", "BB", "CCC", "DDDD", "EEEEE", "FFFFFF"], "meta": 0x42},
]


def make_case(rng):
    pool = ["", "x", "Fire", "Cold", "Lightning", "Sanctuary 1.14d"]
    n = rng.randint(0, 6)
    return {"lines": [rng.choice(pool) for _ in range(n)], "meta": rng.randrange(1 << 32)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=25)
    ap.add_argument("--seed", type=int, default=471)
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
    rig = Rig(machine)
    actuals = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, rig, case)
        exp = predict(case)
        actuals.append((case, actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: text_lines_copy ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
