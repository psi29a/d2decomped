# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006646a0 (overlay_row_flags_out) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python overlay_row_flags_out.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006646a0

FUN_006646a0 is one of seven Overlay.txt row accessors and the only one that
takes outputs (measured 2026-12-05). Six stack dwords, ret 0x18: an index plus
five out-pointers. The guards match overlay_row_dword_44 on the count at
[0x744304]+0xbc0 and table pointer +0xbbc; a failing guard (negative index, an
index at or past the count, or a zero row) zeroes all five outputs and returns
0. Otherwise it copies row +0x70/+0x74 into the two dword outs and the bytes at
+0x7d/+0x7e/+0x7f into the three byte outs, and returns 1 when either dword out
is nonzero. The oracle scripts one table row per case with canary-filled output
blocks and checks every field on both return paths.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6646A0

MASK32 = 0xFFFFFFFF
PAD = 32
STRIDE = 0x84
CANARY_BYTE = 0xCD


class CaseFailure(Exception):
    pass


def rig(machine, count, row_values):
    """Scripted table; row_values[i] = (d70, d74, b7d, b7e, b7f)."""
    base = machine.alloc(0xC00 + 2 * PAD)
    machine.mu.mem_write(base, b"\xc3" * (0xC00 + 2 * PAD))
    b = base + PAD
    rows = machine.alloc((max(count, 4) + 2) * STRIDE + 2 * PAD)   # room for one row past the count too
    machine.mu.mem_write(rows, b"\xc7" * ((max(count, 4) + 2) * STRIDE + 2 * PAD))
    r = rows + PAD
    for i, vals in enumerate(row_values[:count]):
        d70, d74, b7d, b7e, b7f = vals
        machine.w32(r + i * STRIDE + 0x70, d70 & MASK32)
        machine.w32(r + i * STRIDE + 0x74, d74 & MASK32)
        machine.w32(r + i * STRIDE + 0x7D, (b7f << 16) | (b7e << 8) | b7d)   # three bytes at once
    machine.w32(b + 0xBBC, r)
    machine.w32(b + 0xBC0, count)
    machine.w32(0x744304, b)
    return r


def alloc_out(machine):
    """One fresh canary-filled output block; the function writes a single field into it."""
    block = machine.alloc(16 + 2 * PAD)
    machine.mu.mem_write(block, b"\xcd" * (16 + 2 * PAD))
    return block + PAD


def call_and_read(machine, index):
    """Call FUN_006646a0 with five fresh output pointers; return (ret, the five outputs)."""
    outs = [alloc_out(machine) for _ in range(5)]
    ret = machine.call(ADDR, index, *outs) & MASK32
    got = (
        machine.r32(outs[0]), machine.r32(outs[1]),
        machine.read(outs[2], 1)[0], machine.read(outs[3], 1)[0], machine.read(outs[4], 1)[0],
    )
    return ret, got


def check_case(machine, index, vals):
    """vals = (d70,d74,b7d,b7e,b7f) for a valid row, or None for a guard failure."""
    ret, got = call_and_read(machine, index)
    if vals is not None:
        d70, d74, b7d, b7e, b7f = vals
        want_ret = 1 if ((d70 & MASK32) | (d74 & MASK32)) else 0
        want_outs = (d70 & MASK32, d74 & MASK32, b7d & 0xFF, b7e & 0xFF, b7f & 0xFF)
    else:
        want_ret = 0
        want_outs = (0, 0, 0, 0, 0)
    if ret != want_ret or got != want_outs:
        raise CaseFailure(f"index {index}: real gave ret={ret} outs={got}, expected ret={want_ret} outs={want_outs}")


def mutated_check(machine, index, vals, mutant):
    """One bent expectation; returns a note when the real function disagrees (mutant caught)."""
    d70, d74, b7d, b7e, b7f = vals
    ret, got = call_and_read(machine, index)
    nonzero_ret = 1 if ((d70 & MASK32) | (d74 & MASK32)) else 0
    if mutant == "swap_out1_out2":                       # the two dword outs would be swapped
        want_ret = nonzero_ret
        want_outs = (d74 & MASK32, d70 & MASK32, b7d & 0xFF, b7e & 0xFF, b7f & 0xFF)
    elif mutant == "drop_last_byte":                     # the third byte out would never be written
        want_ret = nonzero_ret
        want_outs = (d70 & MASK32, d74 & MASK32, b7d & 0xFF, b7e & 0xFF, CANARY_BYTE)
    elif mutant == "ret_always_one":                     # the return would ignore both dword outs
        want_ret = 1
        want_outs = (d70 & MASK32, d74 & MASK32, b7d & 0xFF, b7e & 0xFF, b7f & 0xFF)
    else:
        raise ValueError(mutant)
    if ret != want_ret or got != want_outs:
        return f"index {index}: real gave ret={ret} outs={got}, bent says ret={want_ret} outs={want_outs}"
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

    n = 6
    scripted = [                                       # varied dwords/bytes so both return paths show up
        (0x11223344, 0x55667788, 0x9a, 0xbb, 0xcc),    # both dwords nonzero -> ret 1
        (0x0000abcd, 0x00000000, 0x10, 0x20, 0x30),    # out2 dword zero, out1 nonzero -> ret 1
        (0x00000000, 0xdeadbeef, 0xff, 0xee, 0xdd),    # out1 dword zero, out2 nonzero -> ret 1
        (0x00000000, 0x00000000, 0xab, 0xcd, 0xef),    # both dwords zero on a valid row -> ret 0, bytes still copied
        (0x7fffffff, 0x80000001, 0x01, 0x02, 0x03),
        (0xc4c5c6c7, 0xfedcba98, 0x45, 0x67, 0x89),
    ]
    rig(machine, n, scripted)
    check_case(machine, -1, None)                      # negative index: no table read at all
    for i in range(n):                                 # every valid row
        check_case(machine, i, scripted[i])
    check_case(machine, n, None)                       # first past-the-count index
    check_case(machine, n + 1, None)                   # and one beyond

    rig(machine, 3, [scripted[0]] * 3)
    machine.w32(machine.r32(0x744304) + 0xBBC, 0)      # table pointer 0: index 0 hits the row==0 guard only
    check_case(machine, 0, None)

    rig(machine, 0, [])                                # count 0: every non-negative index fails
    for i in (0, 1):
        check_case(machine, i, None)

    rng = random.Random(args.seed)                     # random indices and row values, including big/negative ones
    for _ in range(args.count):
        n_rows = rng.randrange(0, 8)
        vals_list = [
            (rng.getrandbits(32), rng.getrandbits(32),
             rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(n_rows)
        ]
        rig(machine, n_rows, vals_list)
        index = rng.choice([-1, -2, 0, rng.randrange(0, 1 << 31), rng.randrange(-(1 << 20), 1 << 20)])
        if 0 <= index < n_rows:                        # the model reads through the scripted pointer
            check_case(machine, index, vals_list[index])
        else:
            check_case(machine, index, None)
    print("all scenarios ok")

    if args.mutation_check:
        mut_vals = [                                   # row 0: dwords differ and b7f != canary; row 1: both dwords zero
            (0x11223344, 0x55667788, 0x9a, 0xbb, 0xef),
            (0x00000000, 0x00000000, 0xab, 0xcd, 0xff),
        ]
        rig(machine, len(mut_vals), mut_vals)          # re-script the fixed table for the mutants
        cases = [
            ("swap_out1_out2", 0),                      # row 0 has d70 != d74
            ("drop_last_byte", 0),                       # row 0 has b7f != canary
            ("ret_always_one", 1),                        # row 1 is valid but both dwords are zero (real returns 0)
        ]
        for name, index in cases:
            note = mutated_check(machine, index, mut_vals[index], name)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()