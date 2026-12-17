# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dde80 (tile_drawn_mark_and_extent) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tile_drawn_mark_and_extent.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dde80

FUN_004dde80 is thiscall with three stack words and `ret 0xc`: ECX the floor
pass's struct (0x7c8a28, lighting.md "The bytes nothing reads"), then a tile
record, and two coordinates. It ORs 0x20000 into the tile's flags word at
+0x14 — the "drawn on screen" bit automap.md describes, set by the floor
draw chain FUN_004de730 -> FUN_004de410 -> FUN_004dde80. Then, when the
struct's word at +0x28 is nonzero, it widens two signed min/max pairs: the
first coordinate into (+0x2c, +0x30) and the second into (+0x34, +0x38). The
pass entry initializes those four words to 0x7fffffff, 0x80000000, 0x7fffffff,
0x80000000 (min first, max second; disasm 0x4de7af..0x4de7c5), and the gate
at +0x28 to 1 only when FUN_004646a0() is nonzero, the level's Levels.txt
byte +9 is nonzero, FUN_0045ae90() returns 0 (no side panel) and the layout
word is 2 (the check level_row_byte_arg_layout_test.py covers, plus the
panel term). XrefsTo found one call site (measured 2026-12-17): FUN_004de410
at 0x4de61f, which passes its stack args 1, 5 and 6 and keeps the struct in
ECX; the same two coordinates also go to FUN_004ddef0 (light_table_8x8) and
FUN_004de190 (vertex_grid_project) in that caller.

## The oracle

Each case allocates a tile record and a struct in scratch memory, presets the
tile's flags word with bits besides 0x20000 and the struct's gate and four
extent words, then calls the entry with the tile and the two coordinates. It
compares the five words the entry may write plus the gate against the model,
the kept EBX/ESI/EDI sentinels, EIP and the stack pointer: the entry's
`ret 0xc` pops the three words, leaving ESP at the stack top. The fixed cases
run a widening case (gate on, both coordinates outside their pairs), a gate
off case with the same coordinates, an initial-extents case with the
coordinates at the pair ends (no update), and an already-drawn tile with
tight pairs. Mutants `drawn_mark_missing`, `drawn_bit_wrong`,
`drawn_clobbers`, `gate_ignored`, `gate_inverted`, `pair_a_min_max_swapped`
and `pair_b_missing` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DDE80
DRAWN = 0x20000            # the "drawn on screen" tile flag (automap.md)
FLAGS_OFF = 0x14           # the tile's flags word
GATE_OFF = 0x28            # the struct's tracking gate
A_MIN_OFF, A_MAX_OFF = 0x2C, 0x30
B_MIN_OFF, B_MAX_OFF = 0x34, 0x38
INT_MIN = -0x80000000
INT_MAX = 0x7FFFFFFF
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 400
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
# (gate, flags0, a_min, a_max, b_min, b_max, coord_a, coord_b); coords signed
FIXED = (
    (1, 0x408, 10, 20, 30, 40, 5, 50),
    (0, 0x402, 10, 20, 30, 40, 5, 50),
    (1, 0x0, 5, 10, -5, 5, 5, -5),         # coords at the pair ends: no move
    (1, DRAWN, 7, 7, 7, 7, 9, 5),
)


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.tile = machine.alloc(0x40)
        self.state = machine.alloc(0x40)


def s32(v):
    """The signed reading of a 32-bit word (the entries compare with JGE/JLE)."""
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def model(gate, flags0, a_min, a_max, b_min, b_max, coord_a, coord_b, claim=None):
    """The five words the entry must leave; a claim plants a fault."""
    a_min, a_max, b_min, b_max = s32(a_min), s32(a_max), s32(b_min), s32(b_max)
    coord_a, coord_b = s32(coord_a), s32(coord_b)
    if claim == "drawn_mark_missing":
        flags = flags0
    elif claim == "drawn_clobbers":
        flags = DRAWN
    else:
        flags = flags0 | (0x40000 if claim == "drawn_bit_wrong" else DRAWN)
    active = gate != 0
    if claim == "gate_ignored":
        active = True
    elif claim == "gate_inverted":
        active = gate == 0
    if active:
        if claim == "pair_a_min_max_swapped":
            if coord_a > a_min:
                a_min = coord_a
            if coord_a < a_max:
                a_max = coord_a
        else:
            if coord_a < a_min:
                a_min = coord_a
            if coord_a > a_max:
                a_max = coord_a
        if claim != "pair_b_missing":
            if coord_b < b_min:
                b_min = coord_b
            if coord_b > b_max:
                b_max = coord_b
    return (flags & 0xFFFFFFFF, a_min & 0xFFFFFFFF, a_max & 0xFFFFFFFF,
            b_min & 0xFFFFFFFF, b_max & 0xFFFFFFFF)


def verify(machine, rig, gate, flags0, a_min, a_max, b_min, b_max,
           coord_a, coord_b, claim=None):
    machine.w32(rig.tile + FLAGS_OFF, flags0)
    machine.w32(rig.state + GATE_OFF, gate & 0xFFFFFFFF)
    machine.w32(rig.state + A_MIN_OFF, a_min & 0xFFFFFFFF)
    machine.w32(rig.state + A_MAX_OFF, a_max & 0xFFFFFFFF)
    machine.w32(rig.state + B_MIN_OFF, b_min & 0xFFFFFFFF)
    machine.w32(rig.state + B_MAX_OFF, b_max & 0xFFFFFFFF)
    machine.call(FUNC, rig.tile, coord_a & 0xFFFFFFFF, coord_b & 0xFFFFFFFF,
                 ecx=rig.state, limit=CALL_LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    want = model(gate, flags0, a_min, a_max, b_min, b_max, coord_a, coord_b, claim)
    got = (machine.r32(rig.tile + FLAGS_OFF),
           machine.r32(rig.state + A_MIN_OFF), machine.r32(rig.state + A_MAX_OFF),
           machine.r32(rig.state + B_MIN_OFF), machine.r32(rig.state + B_MAX_OFF))
    if got != want:
        raise CaseFailure(f"words {[hex(v) for v in got]} want {[hex(v) for v in want]}")
    if machine.r32(rig.state + GATE_OFF) != gate & 0xFFFFFFFF:
        raise CaseFailure("the gate word moved")
    for reg, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                      (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        raise CaseFailure("stack pointer moved")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261249)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    seed = args.seed
    while made < args.count:
        if made < len(FIXED):
            case = FIXED[made]
        else:
            rng = random.Random(seed + made)
            case = (
                rng.choice((0, 1, 1, 0x7FFFFFFF, 0xFFFFFFFF)),
                rng.choice((0, 0x408, DRAWN, 0x20408, 0x800)),
                rng.choice((INT_MAX, INT_MIN, 0, 10, rng.randrange(-0x10000, 0x10000))),
                rng.choice((INT_MIN, INT_MAX, 0, 20, rng.randrange(-0x10000, 0x10000))),
                rng.choice((INT_MAX, INT_MIN, 0, 30, rng.randrange(-0x10000, 0x10000))),
                rng.choice((INT_MIN, INT_MAX, 0, 40, rng.randrange(-0x10000, 0x10000))),
                rng.choice((INT_MIN, INT_MAX, -1, 0, 1, 5, 50,
                            rng.randrange(INT_MIN, INT_MAX + 1))),
                rng.choice((INT_MIN, INT_MAX, -1, 0, 1, 5, 50,
                            rng.randrange(INT_MIN, INT_MAX + 1))),
            )
        gate, flags0, a_min, a_max, b_min, b_max, coord_a, coord_b = case
        try:
            verify(machine, rig, gate, flags0, a_min, a_max, b_min, b_max,
                   coord_a, coord_b)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({case}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004dde80 tile_drawn_mark_and_extent")

    if args.mutation_check:
        claims = ("drawn_mark_missing", "drawn_bit_wrong", "drawn_clobbers",
                  "gate_ignored", "gate_inverted", "pair_a_min_max_swapped",
                  "pair_b_missing")
        for claim in claims:
            caught = False
            for case in FIXED:
                gate, flags0, a_min, a_max, b_min, b_max, coord_a, coord_b = case
                try:
                    verify(machine, rig, gate, flags0, a_min, a_max, b_min, b_max,
                           coord_a, coord_b, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004dde80.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()