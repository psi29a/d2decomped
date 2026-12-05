# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00526590 (wide_casefold_strcmp) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python wide_casefold_strcmp.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00526590

FUN_00526590 is the case-folded three-way comparison of two NUL-terminated
wide strings, beside FUN_00526490 (ascii_casefold_equal) and using the same
cp1252 uppercase table at 0x730578. It is a fastcall: ECX points at the first
string, EDX at the second, no stack arguments, plain RET with the sign in EAX
(-1, 0 or +1 like strcmp/wcscmp). XrefsTo finds two callers, FUN_00435030 and
FUN_00436910 (measured 2026-12-05); neither has a names.tsv row yet.

Per iteration both current characters are compared: below 0x100 each is
replaced by its table entry first, then the folded values compare unsigned; a
mismatch returns -1 or +1 according to which side is smaller (no distance).
When one string ends, the other decides the sign: s1 ending first returns -1
only if s2 still has characters, s2 ending first returns +1.

The oracle builds NUL-terminated buffers in the heap and compares the real code
against an independent model on fixed pairs (folding both orderings, the
non-monotonic 0x9a/0x9b/0x9c zone, the accented range against the folding
threshold, exhaustion on both sides, equal lengths beyond the threshold) plus
random strings biased toward those zones. `--mutation-check` plants one defect
in the model per run; every mutant must be caught by a fixed pair.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x526590

TABLE = 0x730578            # cp1252 uppercase map, u16 entries
ENTRIES = 0x100


class CaseFailure(Exception):
    pass


def read_table(machine):
    return [int.from_bytes(machine.read(TABLE + i * 2, 2), "little") for i in range(ENTRIES)]


def model(s1, s2, table, mutation=None):
    """Independent Python mirror of FUN_00526590 over two character lists
    (NUL-terminated by construction). `mutation` plants one defect; the real
    code must not match it."""
    def fold(c):
        limit = 0x7F if mutation == "threshold_7f" else 0x100
        if c < limit:
            index = (c + 1) & 0xFF if mutation == "off_by_one_index" else c
            return table[index]
        return c

    i = 0
    while True:
        a = s1[i] if i < len(s1) else 0
        b = s2[i] if i < len(s2) else 0
        if a == 0:
            result = -1 if b != 0 else 0
            return -result if mutation == "sign_flip" and result else result
        if b == 0:
            return 1
        fa = a if mutation == "fold_first_never" else fold(a)
        fb = b if mutation == "fold_second_never" else fold(b)
        if fa != fb:
            result = -1 if fa < fb else 1
            return -result if mutation == "sign_flip" else result
        i += 1


def buffer_for(machine, chars):
    """A NUL-terminated heap buffer of the given characters."""
    padded = list(chars) + [0]
    buf = machine.alloc(len(padded) * 2)
    machine.mu.mem_write(buf, b"".join(h.to_bytes(2, "little") for h in padded))
    return buf


def compare(machine, table, s1_chars, s2_chars, mutation):
    """One string pair through the real code and the model (optionally defective)."""
    ptr1 = buffer_for(machine, s1_chars)
    ptr2 = buffer_for(machine, s2_chars)
    got_ret = machine.call(ADDR, ecx=ptr1, edx=ptr2, limit=20_000) & 0xFFFFFFFF
    want_ret = model(list(s1_chars), list(s2_chars), table, mutation=mutation)
    got_signed = got_ret - (1 << 32) if got_ret >= 1 << 31 else got_ret
    if got_signed != want_ret:
        raise CaseFailure(f"s1={s1_chars}, s2={s2_chars}: return = {got_signed}, want {want_ret}")


FIXED_CASES = [
    ([0x61], [0x41]),                       # 'a' vs 'A': folding equalizes them
    ([0x41], [0x61]),                       # reversed order, so a raw second operand would diverge
    ([0x9B], [0x9A]),                       # non-monotonic zone: a shifted index flips the sign
    ([0xE9], [0xC9]),                       # accented char equals its upper form only when folded
    ([], []),                               # both empty: zero
    ([0x61], []),                           # s1 ends first with characters left in s2
    ([], [0x41]),                           # s2 ends first: +1 regardless of folding
    ([0x61, 0x62, 0x63], [0x41, 0x42, 0x43]),   # multi-character equal after folding
    ([0x4E2, 0x4E3], [0x4E2, 0x4E3]),       # beyond the threshold: exact units
]

MUTATIONS = [
    "fold_first_never",     # first string compared raw
    "fold_second_never",    # second string compared raw
    "off_by_one_index",     # table index shifted by one (wraps)
    "threshold_7f",         # only units below 0x7f fold, skipping the cp1252 highs
    "sign_flip",            # the three-way result negated when nonzero
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--count", type=int, default=300)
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
    table = read_table(machine)

    rng = random.Random(args.seed)

    def random_string():
        chars = []
        for _ in range(rng.randrange(0, 7)):
            pick = rng.random()
            if pick < 0.4:
                chars.append(rng.choice([ord(c) for c in "aAbBzZ\xe9\xce"]))   # letters and accents
            elif pick < 0.6:
                chars.append(rng.choice([0x9A, 0x9B, 0x9C]))    # non-monotonic zone
            else:
                chars.append(rng.randrange(0x10000))
        return chars

    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append((random_string(), random_string()))

    for case_index, (s1, s2) in enumerate(cases):
        try:
            compare(machine, table, s1, s2, None)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")
    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, (s1, s2) in enumerate(FIXED_CASES):
            try:
                compare(machine, table, s1, s2, mutation)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {mutation}: NOT CAUGHT")
            uncaught.append(mutation)
        else:
            print(f"mutant {mutation}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()