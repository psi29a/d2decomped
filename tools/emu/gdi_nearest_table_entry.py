# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c8110 (gdi_nearest_table_entry) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gdi_nearest_table_entry.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c8110

FUN_006c8110 scans a 256-entry table at 0x989c40 (four bytes apart; only the
first three are used) and returns the index of the closest
entry to a colour made of three dwords: entry byte +0 is compared against
EDX, +1 against the stack argument at [ebp+8], +2 against ECX (`ret 4`, no
callee cleanup). For every entry i from 1 to 255 — index 0 is skipped — it
sums |t[i+0] - EDX| + |t[i+1] - a| + |t[i+2] - ECX| and keeps the smallest
distance, first of equal distances winning; EAX gets that index. The table
contents in game.exe are runtime data (zero in a fresh image), so the oracle
plants its own 1024 bytes there and requires EAX to match the model on every
case. XrefsTo found no caller and no callee. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C8110
TABLE = 0x989C40

# Synthetic table contents (the game leaves this region zeroed in a fresh
# image): entries 1..255 follow a collision-free byte formula, except the
# deliberate tie pair at entries 3 and 9 which share one triple. Entry 0 is a
# distinctive triple that no other entry uses.
TIE = (0x21, 0x42, 0x63)
ENTRY0 = (0xAA, 0xBB, 0xCC)


def entries():
    table = {}
    for i in range(1, 256):
        if i in (3, 9):                       # duplicate triple -> equal-distance tie
            table[i] = TIE
        else:
            table[i] = ((17 * i) & 0xFF, (5 * i) & 0xFF, (29 * i) & 0xFF)
    return table


TABLE_TRIPLES = entries()


def flat_table():
    """The 1024 bytes the oracle writes at TABLE."""
    flat = bytearray(1024)
    for i in range(1, 256):
        flat[4 * i:4 * i + 3] = bytes(TABLE_TRIPLES[i])
    flat[0:3] = bytes(ENTRY0)
    return bytes(flat)


def model(edx, stack_arg, ecx, mutation):
    """The model for FUN_006c8110, with an optional planted defect.

    Returns the expected EAX: the winning entry index. The loop covers i from
    1 to 255 and keeps the smallest distance, first of equal distances.
    """
    lo = 0 if mutation == "scan_from_zero" else 1        # bug: scan starts at index 0
    hi = 254 if mutation == "scan_stop_255" else 256     # bug: the last entry is skipped
    best = 0
    best_dist = 0x2710                                   # the code's MOV ECX,0x2710
    for i in range(lo, hi):
        triple = ENTRY0 if i == 0 else TABLE_TRIPLES[i]
        e0, e1, e2 = triple
        if mutation == "pair_swapped":                   # bug: +0 vs the stack arg, +1 vs EDX
            d = abs(e0 - stack_arg) + abs(e1 - edx) + abs(e2 - ecx)
        elif mutation == "squared_sum":                  # bug: squared distances instead of sums
            d = (e0 - edx) ** 2 + (e1 - stack_arg) ** 2 + (e2 - ecx) ** 2
        elif mutation == "signed_sum":                   # bug: no absolute values
            d = (e0 - edx) + (e1 - stack_arg) + (e2 - ecx)
        else:
            d = abs(e0 - edx) + abs(e1 - stack_arg) + abs(e2 - ecx)
        if d < best_dist or (mutation == "ties_last" and d == best_dist):  # bug: ties pick the last index
            best_dist = d
            best = i
    return best


def fixed_cases():
    # Boundary values on all three inputs, then colours crafted so the winner
    # is the tie pair's first entry (3), an interior entry (100) and the last
    # entry (255): (edx, stack_arg, ecx).
    grid = [v for v in (0, 1, 127, 128, 254, 255)]
    cases = [(a, b, c) for a in grid for b in grid for c in grid]
    cases += [
        (0x21, 0x42, 0x63),      # colour at the duplicated triple -> winner 3, ties keep the first
        (0xAA, 0xBB, 0xCC),      # colour equal to entry 0's triple -> entry 0 never wins in the real code
        (185, 255, 224),         # winner 255
        (123, 241, 92),          # winner 100
    ]
    return cases


def random_cases(rng, n):
    return [tuple(rng.getrandbits(8) for _ in range(3)) for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))
    machine.mu.mem_write(TABLE, flat_table())            # planted table contents

    def run_case(edx, stack_arg, ecx):
        return machine.call(ADDR, stack_arg, ecx=ecx, edx=edx, limit=1_000_000)

    for number, (edx, stack_arg, ecx) in enumerate(cases):
        got = run_case(edx, stack_arg, ecx)
        want = model(edx, stack_arg, ecx, None)
        if got != want:
            raise SystemExit(
                f"case {number} edx={edx} a=[ebp+8]={stack_arg} ecx={ecx} "
                f"got={got & 0xFF:x} want={want:x}")
    print(f"ok: {len(cases)} cases of FUN_006c8110 (gdi_nearest_table_entry)")

    if args.mutation_check:
        for mutation in (
                "scan_from_zero", "scan_stop_255", "squared_sum",
                "pair_swapped", "signed_sum", "ties_last"):
            first_bad = None
            for number, (edx, stack_arg, ecx) in enumerate(cases):
                got = run_case(edx, stack_arg, ecx)
                want = model(edx, stack_arg, ecx, mutation)
                if got != want:
                    first_bad = (number, edx, stack_arg, ecx, got & 0xFF, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, edx, stack_arg, ecx, got_want_idx, want_idx = first_bad
            print(
                f"caught {mutation}: case {number} edx={edx} a=[ebp+8]={stack_arg} "
                f"ecx={ecx} real returns {got_want_idx:x}, defect would return {want_idx:x}")


if __name__ == "__main__":
    main()