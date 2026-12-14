# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004ddfd0 (lighting_vertex_grid) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python lighting_vertex_grid.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ddfd0

FUN_004ddfd0 (EAX a mode, ECX a 6 x 6 grid buffer, three stack words, `RET
0xc`, no calls) fills the lighting pass's vertex grid that lighting.md's 3D
path describes; its only caller is `FUN_004de410` at `0x4de567`. In order:

* mode 1 subtracts the environment offset `q = (g + (g < 0 ? 3 : 0)) >> 2`
  from the first stack word, mode 2 adds it, and any other mode leaves it —
  with `g` at `[0x71146c]`, read as a signed word;
* then over rows i = 0..5 and columns j = 0..5 of 12-byte cells from the
  buffer, each written cell gets `FF FF FF FF`, `((j - i) << 4) + word1` at
  +4 and `word3 + (i + j) * 8` at +8;
* a zero fourth stack word writes all 36 cells; a nonzero one writes only
  the four corners, i = 0 or 5 with j = 0 or 5.

## The oracle

The buffer starts as solid dirty bytes and every one of its 432 bytes
(`GRID * GRID * CELL`, `0x1b0`) is compared against the model afterwards, so skipped rows, swapped formulas and
the corner rule all show up. The global is set per case, negatives included
(the `+3` term only bites there).

`--mutation-check` flips one formula per defect: `mode_sign_flip`,
`corner_rule_ignored`, `dx_sign_flip`, `dy_multiplier_wrong` and
`grid_rows_off`.

d2d has no counterpart of this vertex fill (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DDFD0            # the vertex grid fill itself; EAX mode, ECX buffer, RET 0xc
OFFSET_GLOBAL = 0x71146C   # the signed environment offset g
GRID = 6
CELL = 0xC
DIRTY = 0xDEADBEEF
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_004ddfd0 on game.exe over one dirty grid buffer per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run_case(self, case):
        m = self.machine
        m.w32(OFFSET_GLOBAL, _u32(case["g"]))
        buffer = m.alloc(GRID * GRID * CELL)
        for off in range(0, GRID * GRID * CELL, 4):
            m.w32(buffer + off, DIRTY)
        ret = m.call(FUNC, case["w1"], case["w3"], case["w4"],
                     ecx=buffer, regs={"eax": case["mode"]}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return ret, bytes(m.read(buffer, GRID * GRID * CELL))


def model(case, mutation=None):
    """The whole 432-byte grid (`GRID * GRID * CELL`) a correct run leaves behind."""
    signed_g = _s32(case["g"])
    q = (signed_g + (3 if signed_g < 0 else 0)) >> 2      # CDQ/AND 3/SAR in the disasm
    w1 = case["w1"]
    mode = _u32(case["mode"])                            # the switch compares the whole dword
    if mutation != "mode_sign_flip":
        if mode == 1:
            w1 = _u32(w1 - q)
        elif mode == 2:
            w1 = _u32(w1 + q)
    rows = range(GRID) if mutation != "grid_rows_off" else range(GRID - 1)
    grid = bytearray(DIRTY.to_bytes(4, "little") * (GRID * GRID * CELL // 4))
    for i in rows:
        corners_only = bool(case["w4"]) and mutation != "corner_rule_ignored"
        if corners_only and i not in (0, GRID - 1):
            continue
        for j in range(GRID):
            if corners_only and j not in (0, GRID - 1):
                continue
            at = (i * GRID + j) * CELL
            dx = _u32((j - i) << 4) if mutation != "dx_sign_flip" else _u32((i - j) << 4)
            dy_mult = 8 if mutation != "dy_multiplier_wrong" else 16
            grid[at:at + 4] = b"\xff\xff\xff\xff"
            grid[at + 4:at + 8] = _u32(dx + w1).to_bytes(4, "little")
            grid[at + 8:at + 12] = _u32(case["w3"] + (i + j) * dy_mult).to_bytes(4, "little")
    return bytes(grid)


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


FIXED_CASES = [
    {"mode": 1, "g": -8, "w1": 0x40, "w3": 0x60, "w4": 1},     # negative g: the +3 term bites; corners only
    {"mode": 2, "g": 16, "w1": 0x100, "w3": -0x20, "w4": 0},   # full grid with a positive adjustment
    {"mode": 0, "g": 5, "w1": 7, "w3": 9, "w4": 0},            # no adjustment at all
    {"mode": 1, "g": 0, "w1": -3, "w3": 0x1234, "w4": 0},      # zero g and a negative word one
]


def make_case(rng):
    return {
        "mode": rng.choice((0, 1, 1, 2, rng.randrange(256))),
        "g": rng.choice((-8, -1, 0, 1, 3, rng.randrange(-0x100, 0x400))),
        "w1": rng.randrange(-0x400, 0x800),
        "w3": rng.randrange(-0x200, 0x400),
        "w4": rng.choice((0, 0, 1, 2, rng.randrange(1, 0x100))),
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES)) + 20
    for number in range(total):
        case = FIXED_CASES[number] if number < len(FIXED_CASES) else make_case(rng)
        _ret, grid = rig.run_case(case)                     # void: returning via RET_MAGIC is the claim
        want = model(case, mutation)
        if grid != want:
            where = next((k for k in range(len(want)) if grid[k] != want[k]), 0)
            row, col = where // CELL, (where % CELL) // 4
            return (f"case {number}: byte {where:#x} (cell row {row}, word {col}) "
                    f"{grid[where]:#02x} != expected {want[where]:#02x}")
    return None


MUTATIONS = [
    "mode_sign_flip",       # modes 1 and 2 would add the offset instead of subtracting it (and vice versa)
    "corner_rule_ignored",   # a nonzero fourth word would write every cell, not only the corners
    "dx_sign_flip",         # +4 would carry (i - j) << 4 instead of (j - i) << 4
    "dy_multiplier_wrong",   # +8 would carry (i + j) * 16 instead of * 8
    "grid_rows_off",        # the last row and column never get written
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES)) + 20} grids from FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()