# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005241c0 (tbl_first_record_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tbl_first_record_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005241c0

FUN_005241c0 takes ECX as an index and EDX as a destination buffer. With
EDX = 0 it RETs right away with the index still in EAX. Otherwise it computes
base = index * 0x5c + 0x882760 and copies five dwords from that block into
[EDX] .. [EDX+0x10], returning the last one. All four call sites (two each in
FUN_00522e10 and FUN_00523060) pass index 0 and a local buffer, then inspect
flag bytes near it (& 7 and & 0xf).

The harness pre-fills the table region with a per-index pattern, gives every
case a freshly allocated destination full of sentinel words, and compares all
five destination words plus the return value. Draws cover index 0, small
indices up to the fill depth, and the EDX = 0 short path.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5241C0

TABLE_BASE = 0x882760                   # first entry in the table
SLOT = 0x5C                             # distance between entries
WORDS = 5                               # dwords copied per call
FILL = 64                               # indices pre-filled in the table region
DST_JUNK = 0xD1D1D1D1                   # sentinel inside the destination buffer


def table_word(index, word):
    """Pattern written into the source region; mirrors what a copy must read."""
    return (0xA700 | index * 0x39) ^ (((index + word) * 4851) & 0xFFFFFFFF)


def model(index, null_dst, mutation):
    """(expected dst words as list of 5 or None, expected return value)."""
    if null_dst:                            # TEST EDX,EDX / JZ arm
        return None, index if mutation != "null_path_returns_zero" else 0
    words = []
    for k in range(WORDS):
        if mutation == "words_shifted_one":  # bug: window one dword late
            words.append(table_word(index, k + 1))
        elif mutation == "index_dropped":    # bug: forgets index * 0x5c
            words.append(table_word(0, k))
        else:
            words.append(table_word(index, k))
    return words, words[-1]


def draw(rng):
    """One case; indices including 0 and the null-destination path."""
    if rng.random() < 0.2:
        return rng.randrange(FILL), True
    return rng.choice([0, 1, 2, 3, rng.randrange(FILL)]), False


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    cases = [draw(rng) for _ in range(args.count)]
    for index in range(FILL):                   # patterned source region, once
        for k in range(WORDS):
            machine.w32(TABLE_BASE + index * SLOT + 4 * k, table_word(index, k))

    def check_one(index, null_dst, mutation):
        dst = 0 if null_dst else machine.alloc(0x20)
        if not null_dst:
            for slot in range(8):                # sentinel across the buffer
                machine.w32(dst + 4 * slot, DST_JUNK)
        want_words, want_ret = model(index, null_dst, mutation)
        got = machine.call(ADDR, ecx=index, edx=dst, limit=2_000) & 0xFFFFFFFF

        problems = []
        if want_words is not None:
            for k, val in enumerate(want_words):
                after = machine.r32(dst + 4 * k)
                if after != val:
                    problems.append(f"dst+{4 * k:#x}={after:#x} want={val:#x}")
        if got != want_ret:
            problems.append(f"EAX={got:#x} want={want_ret:#x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: index={case[0]} null={case[1]} "
                             f"{'; '.join(problems[:2])}")
    print(f"ok: {args.count} cases of FUN_005241c0 (tbl_first_record_copy)")

    if args.mutation_check:
        for mutation in ("index_dropped", "words_shifted_one", "null_path_returns_zero"):
            rng = random.Random(args.seed + 977)
            caught = False
            for case in [draw(rng) for _ in range(args.count * 2)]:
                problems = check_one(*case, mutation)
                if problems:
                    print(f"caught {mutation}: index={case[0]} null={case[1]} "
                          f"{problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutation {mutation} produced no divergence")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())