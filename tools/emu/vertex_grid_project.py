# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's 6x6 vertex-grid projector (FUN_004de190), one of the
3D-path vertex fillers lighting.md cites for a 0x100-material floor/roof.

Run: cd tools/emu && .venv/bin/python vertex_grid_project.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004de190

FUN_004de190 (thiscall, `ret 0x10`): ECX = a 432-byte buffer of thirty-six
12-byte vertices; EAX selects an offset sign; the four stack words are x-base
(param_2), y-base (param_3), a renderer flag (param_4) and a corner-only flag
(param_5).  For each vertex it calls renderer_project (FUN_004f6760, which the
oracle hooks) with (col+x-base)<<16, (row+y-base)<<16, param_4, the vertex's
+4 slot and its +8 slot; then adds a signed value derived from DAT_0071146c to
the +4 slot (negated for EAX 1, taken positive for EAX 2, zero otherwise); then
writes 0xff to the vertex's first four bytes.  A vertex is projected when
param_5 is 0 (all thirty-six) or when its column and row are both 0 or 5 (the
four corners).  DAT_0071146c holds 640 in the image; each case sets it so the
signed-divide path and a non-zero offset are exercised.  renderer_project is
hooked: it records the five arguments and writes a sentinel into the +4 slot,
so the later += is checkable independent of the buffer's start content.  No MPQs
are read; the renderer's driver asserts stay unrun.

    004de1ac  MOV EAX,[0x71146c] ; CDQ ; AND EDX,3 ; ADD EAX,EDX ; SAR EAX,2
    004de208  LEA ECX,[EBX+EAX] ; SHL ECX,0x10      ; (col + param_2) << 16
    004de218  ADD dword ptr [EDI],EDX               ; *(vert+4) += local_8
    004de21d  MOV byte ptr [ESI],0xff  (+1, +3, +2) ; first four bytes 0xff
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

FUNC = 0x4DE190
NAME = "vertex_grid_project"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
PROJECT = 0x4F6760
DAT = 0x71146C
SENTINEL = 0xDEADBEEF
GRID = 6
CELLS = GRID * GRID
CELL = 12
CALL_LIMIT = 100_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def local_offset(dat, sel, mutation=None):
    """The dword added to a projected vertex's +4 slot: DAT_0071146c rounded
    toward -inf by the CDQ/AND-3/SAR trick, negated for sel 1 and kept for
    sel 2 (zero otherwise)."""
    edx = 3 if signed(dat) < 0 else 0
    magnitude = signed((dat + edx) & 0xFFFFFFFF) >> 2   # SAR EAX,2 on the sum
    sign = -1 if sel == 1 else 1 if sel == 2 else 0
    if mutation == "offset_sign_flip":
        sign = -sign
    return (sign * magnitude) & 0xFFFFFFFF


def init_cell(index):
    """The three dwords a vertex starts with, distinct per position so any
    stray write shows."""
    return (0x1000 + index, 0x2000 + index, 0x3000 + index)


def fixed_cases():
    """Hand-picked: sel across 0..2 with DAT 640 and a negative DAT; param_5 both
    ways so the corner selection and the offset sign are each pinned."""
    return [
        {"sel": 2, "p2": 100, "p3": 200, "p4": 7, "p5": 0, "dat": 640},
        {"sel": 1, "p2": 5, "p3": 9, "p4": 3, "p5": 0, "dat": 640},
        {"sel": 0, "p2": 40, "p3": 80, "p4": 1, "p5": 0, "dat": 640},
        {"sel": 2, "p2": 100, "p3": 200, "p4": 7, "p5": 1, "dat": 640},
        {"sel": 1, "p2": 1, "p3": 2, "p4": 9, "p5": 1, "dat": 640},
        {"sel": 2, "p2": 7, "p3": 8, "p4": 2, "p5": 0, "dat": -640},
    ]


def random_case(rng):
    sel = rng.choice([0, 1, 2, 3])
    dat = rng.choice([640, -640, rng.getrandbits(31), -rng.getrandbits(31), 0])
    return {"sel": sel, "p2": rng.getrandbits(32), "p3": rng.getrandbits(32),
            "p4": rng.getrandbits(32), "p5": rng.randrange(2), "dat": dat}


def vertices(case, base, mutation=None):
    """The buffer's expected end state (thirty-six (d,d,d) triples) plus the
    ordered renderer_project calls, from the case and the buffer address."""
    p2, p3, p4, p5 = case["p2"], case["p3"], case["p4"], case["p5"]
    offset = local_offset(case["dat"], case["sel"], mutation)
    out = []
    calls = []
    for index in range(CELLS):
        row, col = divmod(index, GRID)
        if mutation == "corner_set_wrong" and p5:
            called = index == 0
        elif mutation == "selector_ignored":
            called = True
        else:
            called = (p5 == 0) or (col in (0, GRID - 1) and row in (0, GRID - 1))
        if not called:
            out.append(init_cell(index))
            continue
        head = 0xFFFFFFFE if mutation == "marker_not_all_ff" else 0xFFFFFFFF
        slot = SENTINEL if mutation == "no_offset_add" else (SENTINEL + offset) & 0xFFFFFFFF
        out.append((head, slot, init_cell(index)[2]))
        if mutation == "xy_coord_swap":
            x, y = (row + p2) << 16, (col + p3) << 16
        else:
            x, y = (col + p2) << 16, (row + p3) << 16
        calls.append((x & 0xFFFFFFFF, y & 0xFFFFFFFF, p4 & 0xFFFFFFFF,
                      base + index * CELL + 4, base + index * CELL + 8))
    return out, calls


MUTATIONS = ("marker_not_all_ff", "no_offset_add", "offset_sign_flip",
             "selector_ignored", "corner_set_wrong", "xy_coord_swap")

OBSERVABLES = ("verts", "calls")


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, list) and isinstance(want, list):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"first difference at element {index}: got={got[index]!r} want={want[index]!r}"
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case sets DAT, builds a fresh vertex buffer, calls the
    function and reads back every vertex."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []

        def project(current):
            args = [current.arg(i) for i in range(5)]
            self.calls.append(tuple(args))
            current.mu.mem_write(args[3], (SENTINEL).to_bytes(4, "little"))
            return 0

        self.machine.hook(PROJECT, project, 5)

    def run(self, case):
        machine = self.machine
        machine.w32(DAT, case["dat"] & 0xFFFFFFFF)
        base = machine.alloc(CELLS * CELL)
        for index in range(CELLS):
            cell = init_cell(index)
            for slot, value in enumerate(cell):
                machine.w32(base + index * CELL + 4 * slot, value)
        self.calls.clear()
        machine.call(FUNC, case["p2"], case["p3"], case["p4"], case["p5"],
                     ecx=base, regs={"eax": case["sel"]}, limit=CALL_LIMIT)
        verts = []
        for index in range(CELLS):
            row = [machine.r32(base + index * CELL + 4 * slot) for slot in range(3)]
            verts.append(tuple(row))
        return {"verts": verts, "calls": list(self.calls),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP), "base": base}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want_verts, want_calls = vertices(case, got["base"], mutation)
        for key, got_v, want_v in ((OBSERVABLES[0], got["verts"], want_verts),
                                   (OBSERVABLES[1], got["calls"], want_calls)):
            if got_v != want_v:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got_v, want_v)}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()