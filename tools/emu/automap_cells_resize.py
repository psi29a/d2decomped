# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dce60 (automap_cells_resize) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python automap_cells_resize.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004dce60

FUN_004dce60 (0x004dce60..0x004dcf0b, 172 bytes) sizes the automap cell
buffer. ESI is the automap object. It takes width from dword +0xc minus
dword +4, divided by 160 toward zero, plus 0xb, and height from dword
+0x10 minus dword +8, divided by 80 toward zero, plus 0xc. The side is
width plus height minus 1, and the cell count is side times side. When
the buffer pointer at +0xeaa8 is null, or the stored count at +0xeaac
differs from the new count, it frees a non-null buffer with
FUN_0040b3c0(buffer, 0x6db9bc, 0x3a, 0) and allocates count times 36
bytes with FUN_0040b380(count * 36, 0x6db9bc, 0x3d, 0), storing the new
pointer at +0xeaa8 and the count at +0xeaac. It always stores the side
at +0xeab0, the width at +0xeab4 and the height at +0xeab8. The callees
are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 4000
SEED = 785
NAME = "automap_cells_resize"

FUNC = 0x004DCE60
FREE = 0x0040B3C0
ALLOC = 0x0040B380


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.obj = machine.alloc(0xEB00)
        self.old = machine.alloc(0x40)
        self.fresh = machine.alloc(0x40)
        self.calls = []
        machine.hook(FREE, self._free, 2)
        machine.hook(ALLOC, self._alloc, 2)

    def reset(self, case):
        self.case = case
        self.calls = []

    def label(self, ptr):
        if ptr == 0:
            return "null"
        if ptr == self.old:
            return "old"
        if ptr == self.fresh:
            return "fresh"
        if ptr == self.obj:
            return "automap"
        return "other"

    def _free(self, e):
        self.calls.append(("free", self.label(e.mu.reg_read(__import__("unicorn.x86_const", fromlist=["UC_X86_REG_ECX"]).UC_X86_REG_ECX)),
                           e.mu.reg_read(__import__("unicorn.x86_const", fromlist=["UC_X86_REG_EDX"]).UC_X86_REG_EDX),
                           e.arg(0), e.arg(1)))
        return 1

    def _alloc(self, e):
        self.calls.append(("alloc", e.mu.reg_read(__import__("unicorn.x86_const", fromlist=["UC_X86_REG_ECX"]).UC_X86_REG_ECX),
                           e.mu.reg_read(__import__("unicorn.x86_const", fromlist=["UC_X86_REG_EDX"]).UC_X86_REG_EDX),
                           e.arg(0), e.arg(1)))
        return self.fresh


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)


def run_case(machine, case):
    rig = RIG
    rig.reset(case)
    snap = dict(case)
    machine.w32(rig.obj + 4, snap["x0"])
    machine.w32(rig.obj + 0xC, snap["x1"])
    machine.w32(rig.obj + 8, snap["y0"])
    machine.w32(rig.obj + 0x10, snap["y1"])
    machine.w32(rig.obj + 0xEAA8, rig.old if snap["has_buf"] else 0)
    machine.w32(rig.obj + 0xEAAC, snap["old_count"])
    machine.w32(rig.obj + 0xEAB0, 0x11111111)
    machine.w32(rig.obj + 0xEAB4, 0x22222222)
    machine.w32(rig.obj + 0xEAB8, 0x33333333)
    machine.call(FUNC, regs={"esi": rig.obj}, limit=LIMIT, require_return=True)
    def rd(off):
        return int.from_bytes(machine.mu.mem_read(rig.obj + off, 4), "little")
    return (rig.label(rd(0xEAA8)), rd(0xEAAC), rd(0xEAB0), rd(0xEAB4), rd(0xEAB8), list(rig.calls))


def tdiv(n, d):
    q = abs(n) // d
    return -q if n < 0 else q


def signed(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def model(case, wdiv=160, hdiv=80, reuse=True):
    width = tdiv(signed(case["x1"]) - signed(case["x0"]), wdiv) + 0xB
    height = tdiv(signed(case["y1"]) - signed(case["y0"]), hdiv) + 0xC
    side = width + height - 1
    count = (side * side) & 0xFFFFFFFF
    calls = []
    buf = "old" if case["has_buf"] else "null"
    stored = case["old_count"]
    need = (not case["has_buf"]) or (not reuse) or stored != count
    if case["has_buf"] and stored != count:
        calls.append(("free", "old", 0x6DB9BC, 0x3A, 0))
    if need:
        if case["has_buf"] and stored == count and not reuse:
            calls.append(("free", "old", 0x6DB9BC, 0x3A, 0))
        calls.append(("alloc", (count * 36) & 0xFFFFFFFF, 0x6DB9BC, 0x3D, 0))
        buf = "fresh"
        stored = count
    return buf, stored, side & 0xFFFFFFFF, width & 0xFFFFFFFF, height & 0xFFFFFFFF, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "width_div_80":
        return model(case, wdiv=80)
    if name == "height_div_160":
        return model(case, hdiv=160)
    if name == "never_reuse":
        return model(case, reuse=False)
    if name == "side_without_minus_one":
        buf, stored, side, width, height, calls = model(case)
        return buf, stored, (side + 1) & 0xFFFFFFFF, width, height, calls
    raise ValueError(name)


MUTATIONS = {
    "width_div_80": "width divided by 80 instead of 160",
    "height_div_160": "height divided by 160 instead of 80",
    "never_reuse": "existing buffer replaced even when the count matches",
    "side_without_minus_one": "side stored as width plus height",
}

BASE = {"x0": 0, "x1": 1600, "y0": 0, "y1": 800, "has_buf": 0, "old_count": 0}

FIXED_CASES = [
    dict(BASE),
    dict(BASE, has_buf=1, old_count=0),
    dict(BASE, x1=0, y1=0),
    dict(BASE, x1=-160, y1=-80),
    dict(BASE, x0=100, x1=500, y0=40, y1=200),
    dict(BASE, has_buf=1, old_count=1764),
    dict(BASE, x1=3200, y1=1600, has_buf=1, old_count=1),
]


def make_case(rng):
    return {
        "x0": rng.randrange(-400, 400),
        "x1": rng.randrange(-2000, 4000),
        "y0": rng.randrange(-200, 200),
        "y1": rng.randrange(-1000, 2000),
        "has_buf": rng.choice([0, 1]),
        "old_count": rng.choice([0, 1, 100, 400]),
    }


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
