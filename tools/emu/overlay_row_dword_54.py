# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006645e0 (overlay_row_dword_54) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python overlay_row_dword_54.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006645e0

FUN_006645e0 is one of seven Overlay.txt row accessors (this twin reads the
dword at +0x54; the others are FUN_00664560, FUN_006645a0, FUN_00664620,
FUN_00664660, FUN_006646a0 and FUN_00664780).
One stack dword, ret 4: a negative index or an index at or past the count
read through [0x744304] (+0xbc0) gives 0; otherwise row = index * 0x84 +
the table pointer at +0xbbc and, when that address is nonzero, it returns
the dword at row +0x54. The table is Overlay.txt's (stride 0x84, datatbls.md
"Token, missile and overlay tables"). Measured 2026-12-05.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6645e0

MASK32 = 0xFFFFFFFF
PAD = 32
STRIDE = 0x84
FIELD = 0x54


class CaseFailure(Exception):
    pass


def rig(machine, count):
    """Scripted table: [0x744304] -> base block; rows and count inside it."""
    base = machine.alloc(0xC00 + 2 * PAD)
    machine.mu.mem_write(base, b"\xc3" *  (0xC00 + 2 * PAD))
    b = base + PAD
    rows = machine.alloc((max(count, 4) + 2) * STRIDE + 2 * PAD)   # room for one row past the count too
    machine.mu.mem_write(rows, b"\xc7" *  ((max(count, 4) + 2) * STRIDE + 2 * PAD))
    r = rows + PAD
    for i in range(count):                                          # per-row patterns, distinct at any stride
        machine.w32(r + i * STRIDE + FIELD, (0x1000 + i) & MASK32)
    machine.w32(b + 0xBBC, r)
    machine.w32(b + 0xBC0, count)
    machine.w32(0x744304, b)
    return r


def check_call(machine, index, want):
    got = machine.call(ADDR, index) & MASK32
    if got != (want & MASK32):
        raise CaseFailure(f"index {index}: returned {got:#x}, model says {want & MASK32:#x}")


def mutated_expected(machine, name, index, count, r):
    """One bent expectation; None when the case cannot see it."""
    if name == "stride_bent_to_0x80":                # rows would be 4 bytes closer each time
        if index >= count or index < 1:
            return None
        return int.from_bytes(machine.read(r + index * 0x80 + FIELD, 4), "little")
    if name == "field_off_by_two":                   # the field would sit at +0x46
        if index >= count or index < 1:
            return None
        return int.from_bytes(machine.read(r + index * STRIDE + FIELD + 2, 4), "little")
    if name == "boundary_inclusive":                 # index == count would be allowed through
        if index != count:
            return None
        return int.from_bytes(machine.read(r + index * STRIDE + FIELD, 4), "little")
    raise ValueError(name)


def mutated_check(machine, name, index, want):
    got = machine.call(ADDR, index) & MASK32
    if got != (want & MASK32):
        return f"index {index}: bent says {want & MASK32:#x}, real gives {got:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))

    n = 5
    rows = rig(machine, n)
    check_call(machine, -1, 0)                        # negative: no table read at all
    for i in range(n):                                # every valid row
        want = int.from_bytes(machine.read(rows + i * STRIDE + FIELD, 4), "little")
        check_call(machine, i, want)
    check_call(machine, n, 0)                         # first past-the-count index
    check_call(machine, n + 1, 0)                     # and one beyond

    rig(machine, 3)
    machine.w32(machine.r32(0x744304) + 0xBBC, 0)     # table pointer 0: only index 0 hits the addr==0 guard
    check_call(machine, 0, 0)

    rig(machine, 0)                           # count 0: every non-negative index fails
    for i in (0, 1):
        check_call(machine, i, 0)

    rng = random.Random(args.seed)                    # random indices, including big ones
    for _ in range(args.count):
        n_rows = rng.randrange(0, 8)
        rig(machine, n_rows)
        rows_i = machine.r32(machine.r32(0x744304) + 0xBC0)   # read the count back from the scripted table
        index = rng.choice([-1, -2, 0, rng.randrange(0, 1 << 31), rng.randrange(-(1 << 20), 1 << 20)])
        want = None
        if 0 <= index < rows_i:                       # the model reads through the scripted pointer
            base_ptr = machine.r32(0x744304)
            r = machine.r32(base_ptr + 0xBBC)
            want = int.from_bytes(machine.read(r + index * STRIDE + FIELD, 4), "little")
        check_call(machine, index, want or 0)
    print("all scenarios ok")

    if args.mutation_check:
        n = 5
        rows = rig(machine, n)                       # re-script the fixed table for the mutants
        cases = [
            ("stride_bent_to_0x80", 1),              # row 1 read at the wrong stride
            ("field_off_by_two", 1),                 # dword from +0x46 instead of +0x44
            ("boundary_inclusive", n),               # index == count would pass in the bent model
        ]
        for name, index in cases:
            want = mutated_expected(machine, name, index, n, rows)
            if want is None:
                raise CaseFailure(f"mutant {name} had no visible case")
            note = mutated_check(machine, name, index, want)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()