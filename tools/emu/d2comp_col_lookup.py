# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the 32-step cel direction/frame lookup FUN_00600c70 against game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python d2comp_col_lookup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

The disassembly (PUSH EBP; MOV EBP,ESP; MOV EAX,[EBP+0xc]; PUSH EAX;
CALL 0x00517abb; SHL EAX,0x5; ADD ESP,0x4; ADD EAX,[EBP+0x8];
MOV EAX,[EAX*0x4 + 0x006e3a20]; POP EBP; RET 0x8) is stdcall, `ret 0x8`:
the first stack argument is the row (a 32-step direction, 0..31), the second
is a direction-count mask. The callee FUN_00517abb returns 0 for a zero mask,
else bsf(mask) + 1 (the 1-based index of the lowest set bit; any other bits
are ignored). The oracle runs the real callee.
The return is the table at 0x006e3a20 read at (col * 32 + row), col =
bsf(mask) + 1: 32 dwords per column. It is the 32-step sibling of
FUN_00600c90 (SHL 0x6, table 0x006e45a0, the 64-step table d2d's
missile_direction/cof_direction use). No callers, no d2d counterpart.

The model reads game.exe's own table at the function's index and compares it
with e.call(0x600c70, row, mask). The mutation-check plants a bug in the
model's index formula (the function is the ground truth) and requires each
mutant to disagree with the function on at least one case.
"""
import argparse
import hashlib
import os
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x600C70
TABLE_32 = 0x6E3A20   # 32 dwords per column (this function's table)
TABLE_64 = 0x6E45A0   # 64 dwords per column (the sibling FUN_00600c90's table)
ROWS_PER_COL_32 = 32
ROWS_PER_COL_64 = 64

MUT = set()
CASES = 13376
FIXED_ROWS = [0, 1, 7, 8, 31]
FIXED_MASKS = [0, 1, 2, 4, 8, 16, 32, 64, 128]


def col(m):
    """FUN_00517abb(m): 0 when m is 0, else the 1-based lowest-set-bit
    column (bsf(m) + 1)."""
    return (m & -m).bit_length() if m else 0


def model(e, row, mask):
    """The value the function should return, with the named mutation planted.

    Stock: table32[col(mask) * 32 + row]. Each mutant changes one part of the
    index formula; a planted bug must disagree with the function on at least
    one case. The table is read live from e so any index (in- or out-of-range)
    matches what the function would read.
    """
    row &= 0xFFFFFFFF
    mask &= 0xFFFFFFFF

    if "wrong_table" in MUT:
        return e.r32(TABLE_64 + 4 * (col(mask) * ROWS_PER_COL_64 + row))
    c = col(mask)
    if "no_plus1" in MUT:
        c = (mask & -mask).bit_length() - 1 if mask else 0
    elif "raw_col" in MUT:
        c = mask
    r = row
    if "arg_swap" in MUT:
        c, r = col(row), mask
    if "no_row" in MUT:
        r = 0
    stride = ROWS_PER_COL_64 if "wrong_shift" in MUT else ROWS_PER_COL_32
    return e.r32(TABLE_32 + 4 * (c * stride + r))


def run(exe, mutation):
    """Run the sweep with `mutation` planted; return (mismatch count, buckets)."""
    path = Path(exe)
    if hashlib.sha256(path.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"requires stock game.exe 1.14d (sha256 of {exe} differs)")
    machine = emu.Emu(str(path))
    MUT.clear()
    MUT.update(mutation)
    rng = random.Random(1)
    cases = [(r, m) for r in FIXED_ROWS for m in FIXED_MASKS]
    while len(cases) < CASES:
        cases.append((rng.randrange(32), rng.getrandbits(7)))
    bad, buckets = 0, {}
    for row, mask in cases:
        got = machine.call(FUNC, row, mask)
        want = model(machine, row, mask)
        key = "ok" if got == want else "value"
        buckets[key] = buckets.get(key, 0) + 1
        if key != "ok":
            bad += 1
            if bad <= 5:
                print(f"row={row} mask={mask:#x} game {got:#010x} model {want:#010x}")
    return bad, buckets


def main():
    """Run the oracle; with --mutation-check prove each mutant is caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", help="game.exe 1.14d (default: $D2_GAME_EXE, else the MPQ folder's bin/game.exe)")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if not args.exe:
        args.exe = os.environ.get("D2_GAME_EXE") or str(Path(emu.data_path()) / "bin" / "game.exe")
    bad, buckets = run(args.exe, ())
    if bad:
        print(f"FAIL: {bad} of {buckets.get('ok', 0) + bad} differ")
        sys.exit(1)
    print(f"ok: {buckets}")
    if args.mutation_check:
        for mut in ("no_plus1", "raw_col", "wrong_shift", "no_row",
                    "wrong_table", "arg_swap"):
            bad, _ = run(args.exe, (mut,))
            print(f"mutant {mut}: {'caught' if bad else 'NOT CAUGHT'} ({bad})")
            if not bad:
                sys.exit(1)
        print("mutation check ok")


if __name__ == "__main__":
    main()
