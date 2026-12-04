# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00404730 (word_code_classify) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python word_code_classify.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00404730

FUN_00404730 reads the word at EAX and classifies it, with no writes anywhere,
plain `RET`: it returns 1 for 0x10b; otherwise SETNZ over the 0x20b comparison,
SUB 1 and AND 2 produce 2 for 0x20b and 0 for every other word. The only caller
is FUN_004049a0 at 0x404a02, which branches on the non-zero result before
copying fields of its record structure. The oracle plants one word per call in
a writable buffer behind guards and requires EAX to match the model, also
asserting the planted word comes back unchanged. `--mutation-check` plants one
defect at a time and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x404730
GUARD = 16           # guards around the planted word, so a stray write is visible

CODE_A = 0x10B       # first magic value: returns 1
CODE_B = 0x20B       # second magic value: returns 2


def model(value, mutation):
    """The expected return value of FUN_00404730 for the word `value`."""
    code_a, code_b = CODE_A, CODE_B
    result_a, result_b = 1, 2
    if mutation == "off_by_one":                          # bug: thresholds one higher
        code_a += 1
        code_b += 1
    elif mutation == "low_byte_compare":                  # bug: only low bytes compared
        code_a &= 0xFF
        code_b &= 0xFF
    elif mutation == "swapped_results":                   # bug: the codes trade results
        result_a, result_b = 2, 1
    elif mutation == "always_zero":                       # bug: classification lost
        return 0
    if value == code_a:
        return result_a
    if value == code_b:
        return result_b
    return 0


def fixed_cases():
    """The two magic words, their neighbours on both sides, low-byte traps and
    the edges of the 16-bit range."""
    return [CODE_A, CODE_B,
            CODE_A - 1, CODE_A + 1, CODE_B - 1, CODE_B + 1,
            0x0B, 0x20B & 0xFF | 0x600, 0x30B, 0xFFFF, 0x0000]


def random_cases(rng, n):
    return [rng.randint(0, 0xFFFF) for _ in range(n)]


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

    def run_case(word):
        before = b"\x5a" * GUARD + struct.pack("<H", word & 0xFFFF) + b"\xa5" * GUARD
        buf = machine.alloc(len(before))
        machine.mu.mem_write(buf, before)
        eax = machine.call(ADDR, regs={"EAX": buf + GUARD}, limit=10_000)
        return word, eax, bytes(machine.read(buf, len(before)))

    def check_one(word, mutation):
        _, got, after = run_case(word)
        want = model(word & 0xFFFF, mutation)
        problems = []
        if after[:GUARD] != b"\x5a" * GUARD or after[-GUARD:] != b"\xa5" * GUARD:
            problems.append("guards clobbered")
        elif after[GUARD:GUARD + 2] != struct.pack("<H", word & 0xFFFF):
            problems.append("planted word changed")
        if got != want:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want:x}")
        return problems

    for number, word in enumerate(cases):
        problems = check_one(word, None)
        if problems:
            raise SystemExit(f"case {number} word={word:#06x}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00404730 (word_code_classify)")

    if args.mutation_check:
        for mutation in ("off_by_one", "low_byte_compare", "swapped_results",
                         "always_zero"):
            caught = None
            for number, word in enumerate(cases):
                problems = check_one(word, mutation)
                if problems:
                    caught = (number, word, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, word, problem = caught
            print(f"caught {mutation}: case {number} word={word:#06x} {problem}")


if __name__ == "__main__":
    main()