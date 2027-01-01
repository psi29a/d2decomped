# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the SOURCE/SBMP.CPP image-kind helper FUN_006c5f40 in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python sbmp_image_kind.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006c5f40

FUN_006c5f40 (register arg, plain `ret`): AX carries the first two bytes of an
image file. `movzx eax, ax` at 0x6c5f40 keeps the low word only, so the upper
bits of EAX never reach the compares. The word 0x50a (the PCX header id) gives
2; the word 0x4d42 (the letters BM) gives 1; anything else gives 3 (TGA). Two
callers: FUN_006c6a80 at 0x6c6af9 and FUN_006c6b70 at 0x6c6c09, both loading
the word from the file's first two bytes and subtracting 1 from the answer.
The oracle runs game.exe's own code over fixed words, words with the upper half
of EAX set, and random words, and compares EAX with a model written from the
disassembly. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only: d2d has no Storm
image loader (storm-bmp.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C5F40
M32 = 0xFFFFFFFF
PCX, BMP = 0x50A, 0x4D42


def kind(word, mutation=None):
    """The model for FUN_006c5f40, with an optional planted defect."""
    compared = word & M32 if mutation == "word_is_the_dword" else word & 0xFFFF
    if compared == PCX:
        return 1 if mutation == "pcx_reads_as_bmp" else 2
    other = compared != BMP
    if mutation == "bmp_reads_as_other":
        other = True
    elif mutation == "other_reads_as_bmp":
        other = False
    return 3 if other else 1


def fixed_cases():
    # The three answers, plus a word whose upper half would change the compare
    # if the movzx were missed, and a couple of neighbours of the two ids.
    return [
        BMP,
        PCX,
        0x0000,
        0xFFFF,
        BMP | 0x0001_0000,                # movzx: still the BMP answer
        PCX | 0xFFFF_0000,                # movzx: still the PCX answer
        BMP + 1,
        PCX - 1,
    ]


def random_cases(rng, n):
    out = []
    for _ in range(n):
        word = rng.getrandbits(16)
        if rng.random() < 0.25:
            word = rng.choice((PCX, BMP))
        if rng.random() < 0.2:
            word |= rng.getrandbits(16) << 16   # upper half set on purpose
        out.append(word)
    return out


def check_case(machine, word, mutation):
    """Runs the function and returns (got, want)."""
    got = machine.call(ADDR, regs={"eax": word & M32}, limit=100_000)
    return got, kind(word, mutation)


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

    for number, word in enumerate(cases):
        got, want = check_case(machine, word, None)
        if got != want:
            raise SystemExit(f"case {number} FUN_{ADDR:08x} eax={word:#010x} "
                             f"got={got:#010x} want={want:#010x}")
    print(f"ok: {len(cases)} cases of the SOURCE/SBMP.CPP image kind "
          f"FUN_{ADDR:08x}")
    if args.mutation_check:
        for mutation in ("pcx_reads_as_bmp", "bmp_reads_as_other",
                         "other_reads_as_bmp", "word_is_the_dword"):
            first_bad = None
            for number, word in enumerate(cases):
                got, want = check_case(machine, word, mutation)
                if got != want:
                    first_bad = (number, word, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, word, got, want = first_bad
            print(f"caught {mutation}: case {number} eax={word:#010x} "
                  f"got={got:#010x} want={want:#010x}")


if __name__ == "__main__":
    main()