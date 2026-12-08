# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064f020 (weapon_class_from_token) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python weapon_class_from_token.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064f020

FUN_0064f020 is called eleven times from FUN_0064f060 (the weapon-class
resolver compcode.md documents) and has no other caller (measured
2026-12-05). One stack dword, ret 4: it linear-searches thirteen entries at
the fixed table 0x6eb748 (key dword +0, value dword +4; the search stops at
index 13) and returns the value of the first key equal to the argument, or 0.
The thirteen rows are class tokens ("bow ", "1hs ", ... as composit_cof.py's
TOKENS shows) mapped to small weapon-class ids 1..13; the six composit tokens
T159 guards sit here at indices 0, 1, 5, 6, 7, 8. The oracle walks every row,
misses near each key (drawing another bit of the same word when a flip lands on
another key, so every row keeps a near-miss exactly one bit from its own key),
and covers the no-match fallback with random values.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64F020

MASK32 = 0xFFFFFFFF
TABLE = 0x6EB748                 # key at +8i, value at +8i+4 (from the disasm)
COUNT = 13

ROWS = [                        # dumped from the stock image on 2026-12-05
    (0x20736831, 2), (0x20746831, 3), (0x20776F62, 1), (0x20736832, 5),
    (0x20746832, 6), (0x20736A31, 8), (0x20746A31, 9), (0x20737331, 0xA),
    (0x20747331, 0xB), (0x20667473, 4), (0x20776278, 7), (0x20317468, 0xC),
    (0x20327468, 0xD),
]
KEYS = {k for k, _ in ROWS}


class CaseFailure(Exception):
    pass


def check_call(machine, key, want):
    got = machine.call(ADDR, key) & MASK32
    if got != (want & MASK32):
        raise CaseFailure(f"key {key:#010x}: returned {got:#x}, model says {want & MASK32:#x}")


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

    for key, want in ROWS:                            # every row of the table
        check_call(machine, key, want)
    print("rows ok")

    rng = random.Random(args.seed)
    near_misses = []
    for key, _ in ROWS:                               # one bit flipped in each key: still a miss
        tried = set()
        while True:                                   # a flip can land on another real key:
            bit = rng.randrange(32)                   # draw another bit of the same word, so the
            tried.add(bit)                            # near-miss stays one bit from its own key
            candidate = key ^ (1 << bit)
            if candidate not in KEYS:
                break
            if len(tried) == 32:                      # all 32 flips are keys: cannot happen here
                raise CaseFailure(f"key {key:#010x}: every single-bit flip is a table key")
        near_misses.append(candidate)
    check_call(machine, 0, 0)                         # the zero key is not in the table
    while len(near_misses) < args.count:
        candidate = rng.getrandbits(32)
        if candidate not in KEYS:
            near_misses.append(candidate)
    for key in near_misses:
        check_call(machine, key, 0)                   # first miss found before the loop ends
    print("misses ok")

    if args.mutation_check:
        mutants = [
            ("last_entry_not_searched", 0x20327468, 0),        # real finds "ht2 " -> 0xd
            ("values_shift_one_row", 0x20667473, ROWS[7][1]),  # bent: "stf " returns the previous row's value
        ]
        for name, key, want in mutants:
            got = machine.call(ADDR, key) & MASK32
            if got != (want & MASK32):
                print(f"mutant {name}: caught — bent says {want:#x}, real gives {got:#x}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        # the fallback mutant: a no-match key where the bent model returns the first row's value
        miss_key, miss_value = 0x12345678, ROWS[0][1]
        got = machine.call(ADDR, miss_key) & MASK32
        if got != (miss_value & MASK32):
            print(f"mutant fallback_first_value: caught — bent says {miss_value:#x}, real gives {got:#x}")
        else:
            raise CaseFailure("mutant fallback_first_value was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()