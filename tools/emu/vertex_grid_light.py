# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's 3D-mode vertex-grid light fill (FUN_004de070), the
flat-tile member of the vertex fillers lighting.md:299 cites (with
FUN_004de260, FUN_004ddfd0 and FUN_004de190).

Run: cd tools/emu && .venv/bin/python vertex_grid_light.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004de070

FUN_004de070 (plain call, `ret 0x20`, eight stack words w0..w7): w0 a 432-byte
buffer of thirty-six 12-byte vertices; w1 the x-origin word; w2 the y-origin
word; w3 the lookup cell-x origin; w4 the lookup cell-y origin; w5 the
environment flag; w6 the offset-sign selector; w7 the corner-only flag.  At
entry it reads the level pointer at DAT_007a0634 and calls the environment
intensity getter FUN_0061c0e0 (hooked; its argument and return are recorded),
then adjusts w1 in place by a signed value derived from DAT_0071146c (negated
for selector 1, kept for selector 2, zero otherwise) and calls the ambient RGB
getter FUN_0061c0b0 with the same level pointer and three output pointers
(hooked; it writes red, green, blue through them).  Rows 0..5 outer, columns
0..5 inner: a vertex is drawn when w7 is 0 or when its row and column are both
0 or 5 (the four corners); +4 receives (col - row) * 16 + adjusted w1, +8
receives w2 + (row + col) * 8.  With w5 zero the light sampler FUN_00475aa0
(hooked) runs with ECX = (col + w3) * 8, EDX = (w4 + row) * 8 and the four
output pointers vert+0..vert+3, its four bytes becoming the vertex head; with
w5 nonzero the vertex head becomes the intensity byte then red, green, blue of
the getter.  DAT_0071146c holds 640 in the image; each case sets it so the
signed-divide path and a non-zero offset are exercised.  The three callees are
hooked: the samplers' colour-toggle rule (DAT_00712b8c) and the getters'
no-environment-record rule stay unrun, the hooks stand in for them and record
their arguments.  No MPQs are read.

    004de095  MOV EAX,[0x71146c] ; CDQ ; AND EDX,3 ; ADD EAX,EDX ; SAR EAX,2
    004de0ff  ADD ECX,dword ptr [EBP + 0xc]      ; (col-row)*16 + adjusted w1
    004de10c  LEA ECX,[EAX + EDX*0x8]            ; w2 + (row+col)*8
    004de15a  CALL 0x00475aa0                    ; ECX (col+w3)*8, EDX (w4+row)*8
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

FUNC = 0x4DE070
NAME = "vertex_grid_light"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ENV_INT = 0x61C0E0      # (level) -> the environment intensity byte
ENV_RGB = 0x61C0B0      # (level, &red, &green, &blue)
SAMPLER = 0x475AA0      # ECX/EDX pre-scaled coords, four output byte pointers
DAT = 0x71146C
ACT = 0x7A0634          # the level pointer both getters receive
GRID = 6
CELLS = GRID * GRID
CELL = 12
NSTACK = 8              # w0..w7, RET 0x20
CALL_LIMIT = 100_000


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def local_offset(dat, sel, mutation=None):
    """The dword added in place to w1: DAT_0071146c divided by four with the
    bias before SAR making it truncate toward zero (with dat -1 the result is 0),
    negated for sel 1 and kept for sel 2 (zero otherwise)."""
    edx = 3 if signed(dat) < 0 else 0
    magnitude = signed((dat + edx) & 0xFFFFFFFF) >> 2   # SAR EAX,2 on the sum
    sign = -1 if sel == 1 else 1 if sel == 2 else 0
    if mutation == "offset_sign_flip":
        sign = -sign
    if mutation in ("offset_selector_ignored",):
        sign = 0
    return (sign * magnitude) & 0xFFFFFFFF


def init_cell(index):
    """The three dwords a vertex starts with, distinct per slot so any stray
    write shows."""
    return tuple(0x100000 + index * 4 + slot for slot in range(3))


def fixed_cases():
    """Hand-picked: the selector across 0..3 with DAT 640, a negative DAT, the
    two extremes of the signed divide; the environment flag and the corner flag
    each pinned both ways; the seven words distinct within a case."""
    def case(**kw):
        base = {"level": 0x21000001, "inten": 0x44, "red": 0x11, "green": 0x22,
                "blue": 0x33, "samp": (0xA1, 0xA2, 0xA3, 0xA4)}
        base.update(kw)
        return base
    return [
        case(sel=2, w1=100, w2=200, w3=300, w4=400, env=0, corner=0, dat=640),
        case(sel=1, w1=5, w2=9, w3=7, w4=8, env=0, corner=0, dat=-640,
             level=0x21000002, inten=0, red=0x7F, green=0x80, blue=0xFF,
             samp=(1, 2, 3, 4)),
        case(sel=0, w1=40, w2=80, w3=1, w4=2, env=1, corner=0, dat=640),
        case(sel=2, w1=13, w2=17, w3=19, w4=23, env=1, corner=1, dat=640),
        case(sel=1, w1=6, w2=12, w3=24, w4=48, env=0, corner=1, dat=640),
        case(sel=3, w1=99, w2=98, w3=97, w4=96, env=0, corner=0, dat=-640),
        case(sel=0, w1=1, w2=2, w3=3, w4=4, env=0, corner=1, dat=0),
        case(sel=2, w1=7, w2=11, w3=13, w4=17, env=1, corner=1, dat=123456),
        case(sel=1, w1=0x7FFFFFFF, w2=0x80000000, w3=0xFFFFFFFF, w4=0x7F000000,
             env=0, corner=0, dat=0x7FFFFFFF),
        case(sel=2, w1=0xFFFFFFFF, w2=1, w3=0, w4=0, env=1, corner=0,
             dat=0x80000000),
    ]


def random_case(rng):
    sel = rng.choice([0, 1, 2, 3, 7, 255])
    dat = rng.choice([640, -640, 0, rng.getrandbits(31), -rng.getrandbits(31),
                      rng.getrandbits(32)])
    return {"sel": sel, "w1": rng.getrandbits(32), "w2": rng.getrandbits(32),
            "w3": rng.getrandbits(32), "w4": rng.getrandbits(32),
            "env": rng.choice([0, 1, rng.randrange(1, 1 << 32)]),
            "corner": rng.choice([0, 1, rng.randrange(1, 1 << 32)]),
            "dat": dat, "level": rng.getrandbits(32),
            "inten": rng.getrandbits(8), "red": rng.getrandbits(8),
            "green": rng.getrandbits(8), "blue": rng.getrandbits(8),
            "samp": tuple(rng.getrandbits(8) for _ in range(4))}


def drawn_at(case, row, col, mutation=None):
    """Whether vertex (row, col) is filled: w7 zero fills the thirty-six, a
    nonzero w7 only the four corners."""
    corner = case["corner"] != 0
    if mutation == "corner_ignored":
        return True
    if mutation == "corner_flag_inverted":
        return (row in (0, GRID - 1) and col in (0, GRID - 1)) if not corner else True
    if not corner:
        return True
    if mutation == "corner_main_diag":
        return row == col
    return row in (0, GRID - 1) and col in (0, GRID - 1)


def vertices(case, base, mutation=None):
    """The buffer's expected end state (thirty-six (d,d,d) triples), the
    ordered sampler calls, the two getter arguments and the adjusted w1 slot."""
    adjusted = (case["w1"] + local_offset(case["dat"], case["sel"], mutation)) & 0xFFFFFFFF
    if mutation == "offset_not_in_vertices":
        vertex_base = case["w1"] & 0xFFFFFFFF
    else:
        vertex_base = adjusted
    out, calls = [], []
    env = [("e0", case["level"] & 0xFFFFFFFF), ("b0", case["level"] & 0xFFFFFFFF)]
    if mutation == "env_calls_per_vertex":
        count = sum(drawn_at(case, *divmod(i, GRID), mutation=None) for i in range(CELLS))
        env *= count
    for index in range(CELLS):
        row, col = divmod(index, GRID)
        if not drawn_at(case, row, col, mutation):
            out.append(init_cell(index))
            continue
        if mutation == "row_col_swap":
            span = row - col
        elif mutation == "height_shift_32":
            span = (col - row) * 2
        else:
            span = col - row
        head1 = (span * 16 + vertex_base) & 0xFFFFFFFF
        if mutation == "sum_to_diff":
            head2 = (case["w2"] + (row - col) * 8) & 0xFFFFFFFF
        elif mutation == "stride_16":
            head2 = (case["w2"] + (row + col) * 16) & 0xFFFFFFFF
        else:
            head2 = (case["w2"] + (row + col) * 8) & 0xFFFFFFFF
        if case["env"] == 0 and mutation != "env_flag_ignored":
            if mutation == "sampler_x_from_row":
                cx = (row + case["w3"]) * 8
            elif mutation == "lookup_origin_swap":
                cx = (col + case["w4"]) * 8
            elif mutation == "sampler_x_drops_origin":
                cx = col * 8
            else:
                cx = (col + case["w3"]) * 8
            if mutation == "sampler_y_from_col":
                dy = (case["w4"] + col) * 8
            elif mutation == "sampler_y_drops_origin":
                dy = row * 8
            else:
                dy = (case["w4"] + row) * 8
            ptrs = [base + index * CELL + slot for slot in range(4)]
            if mutation == "sampler_ptr_reversed":
                ptrs = ptrs[::-1]
            calls.append((cx & 0xFFFFFFFF, dy & 0xFFFFFFFF, *ptrs))
            s0, s1, s2, s3 = case["samp"]
            head0 = s0 | (s1 << 8) | (s2 << 16) | (s3 << 24)
        else:
            if mutation == "env_no_intensity":
                head0 = init_cell(index)[0] & 0xFF
            else:
                head0 = case["inten"] & 0xFF
            red, green, blue = case["red"] & 0xFF, case["green"] & 0xFF, case["blue"] & 0xFF
            if mutation == "env_first_two_swapped":
                red, head0 = head0, red
            if mutation == "env_gb_swapped":
                green, blue = blue, green
            head0 |= red << 8 | green << 16 | blue << 24
        out.append((head0, head1, head2))
    return out, calls, env, adjusted


MUTATIONS = ("offset_sign_flip", "offset_selector_ignored", "offset_not_in_vertices",
             "row_col_swap", "height_shift_32", "sum_to_diff", "stride_16",
             "corner_ignored", "corner_flag_inverted", "corner_main_diag",
             "env_flag_ignored", "env_no_intensity", "env_first_two_swapped",
             "env_gb_swapped", "env_calls_per_vertex", "sampler_ptr_reversed",
             "sampler_x_from_row", "sampler_y_from_col", "sampler_x_drops_origin",
             "sampler_y_drops_origin")

OBSERVABLES = ("verts", "calls", "env", "arg1")


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, list) and isinstance(want, list):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at element {index}: "
                        f"got={got[index]!r} want={want[index]!r}")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case sets DAT and the level pointer, builds a fresh
    vertex buffer, calls the function and reads back the buffer, the hooked
    calls and the adjusted w1 slot."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.env = []
        self.cur = None

        def env_int(current):
            self.env.append(("e0", current.arg(0)))
            return self.cur["inten"]

        def env_rgb(current):
            self.env.append(("b0", current.arg(0)))
            for slot, key in ((1, "red"), (2, "green"), (3, "blue")):
                current.mu.mem_write(current.arg(slot), bytes([self.cur[key] & 0xFF]))
            return 0

        def sampler(current):
            cx = current.mu.reg_read(UC_X86_REG_ECX)
            dy = current.mu.reg_read(UC_X86_REG_EDX)
            ptrs = [current.arg(slot) for slot in range(4)]
            self.calls.append((cx, dy, *ptrs))
            for slot, byte in enumerate(self.cur["samp"]):
                current.mu.mem_write(ptrs[slot], bytes([byte & 0xFF]))
            return 0

        self.machine.hook(ENV_INT, env_int, 1)
        self.machine.hook(ENV_RGB, env_rgb, 4)
        self.machine.hook(SAMPLER, sampler, 4)

    def run(self, case):
        machine = self.machine
        machine.w32(DAT, case["dat"] & 0xFFFFFFFF)
        machine.w32(ACT, case["level"] & 0xFFFFFFFF)
        base = machine.alloc(CELLS * CELL)
        for index in range(CELLS):
            for slot, value in enumerate(init_cell(index)):
                machine.w32(base + index * CELL + 4 * slot, value)
        self.calls.clear()
        self.env.clear()
        self.cur = case
        entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + NSTACK)
        machine.call(FUNC, base, case["w1"], case["w2"], case["w3"], case["w4"],
                     case["env"], case["sel"], case["corner"], limit=CALL_LIMIT)
        verts = []
        for index in range(CELLS):
            row = [machine.r32(base + index * CELL + 4 * slot) for slot in range(3)]
            verts.append(tuple(row))
        return {"verts": verts, "calls": list(self.calls), "env": list(self.env),
                "arg1": machine.r32(entry_sp + 8), "base": base,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "want_esp": entry_sp + 4 + 4 * 8}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = vertices(case, got["base"], mutation)
        for key, got_v, want_v in zip(OBSERVABLES, (got["verts"], got["calls"],
                                                    got["env"], got["arg1"]), want,
                                       strict=True):
            if got_v != want_v:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got_v, want_v)}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
        if got["esp"] != got["want_esp"]:
            return (f"case {number} FUN_{FUNC:08x} unbalanced stack: "
                    f"esp=0x{got['esp']:08x} want=0x{got['want_esp']:08x}")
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()