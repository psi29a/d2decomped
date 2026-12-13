# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005243e0 (record_882878_build) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_882878_build.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005243e0

FUN_005243e0 turns a scratch record into one entry of the table at
DAT_0x882878. Thiscall: ECX points at 52 words it reads, EDX receives 52
words, plain `ret`. Its one caller FUN_00524780 fills the scratch with
FUN_00524360 (`copy_and_expand_words`) and then scales an index onto
DAT_0x882878 + index * 0x68, and 0x68 is the 52 words this writes;
FUN_00524540 (`record_882878_fold`) folds that entry afterwards.

The reading is a fixed permutation of the 52 words with two operations
applied to some of them. The entry fills from its top slot downward. The
head of the record lands at the top: the first word inverted, the second
and third negated, the fourth inverted. Seven rounds of six words then
take the record from word 4 upward: the inverse of the third word of the
round, the negation of the fifth, the negation of the fourth, the inverse
of the sixth, then the first and second words as they stand. The bottom
six slots come from the tail of the record: the inverse of word 48, the
negation of word 49, the negation of word 50, the inverse of word 51,
then words 46 and 47 as they stand. The inverse is FUN_005242f0
(`inverse_mod_65537`, frontier-ring.md), called at six sites, and the
negation is a 16-bit `NEG`.

The oracle runs game.exe's own code for both halves: it calls
FUN_005242f0 for each word the entry inverts, so the model predicts the
52 words from the 52 inputs and the permutation, and compares them with
what the call wrote. `--mutation-check` plants one defect at a time in
the permutation and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5243E0
INVERSE_MOD = 0x5242F0          # FUN_005242f0 (inverse_mod_65537), thiscall on ECX
RECORD_WORDS = 52               # the words the function reads
OUT_WORDS = 52                  # the words it writes, 0x68 bytes of a table entry
RECORD_BYTES = 0x80             # the source block, past the record with slack
GUARD = 32
POISON = 0x5E
LIMIT = 200000
ROUNDS = 7


def inverse(machine, value):
    """The stock inverse of one word, run for real."""
    return machine.call(INVERSE_MOD, ecx=value & 0xFFFF, limit=LIMIT) & 0xFFFF


def neg(value):
    """A 16-bit NEG."""
    return (-value) & 0xFFFF


def record(words):
    """Pad a record with the slack the source block carries."""
    if len(words) != RECORD_WORDS:
        raise ValueError(f"a record holds {RECORD_WORDS} words, got {len(words)}")
    return list(words) + [0x100 + i for i in range(RECORD_BYTES // 2 - RECORD_WORDS)]


def model(words, inverse_of):
    """Predict the 52 words of one entry."""
    entry = [0] * OUT_WORDS
    for round_index in range(ROUNDS):
        base = 4 + 6 * round_index
        low = 42 - 6 * round_index
        entry[low + 0] = inverse_of(words[base + 2])
        entry[low + 1] = neg(words[base + 4])
        entry[low + 2] = neg(words[base + 3])
        entry[low + 3] = inverse_of(words[base + 5])
        entry[low + 4] = words[base]
        entry[low + 5] = words[base + 1]
    entry[48] = inverse_of(words[0])
    entry[49] = neg(words[1])
    entry[50] = neg(words[2])
    entry[51] = inverse_of(words[3])
    entry[0] = inverse_of(words[48])
    entry[1] = neg(words[49])
    entry[2] = neg(words[50])
    entry[3] = inverse_of(words[51])
    entry[4] = words[46]
    entry[5] = words[47]
    return entry


def apply_mutation(words, mutation):
    """The entry a defect describes; the plain one is the model itself."""
    def inverse_of(value):
        return inverse_cache[value]

    entry = model(words, inverse_of)
    if mutation == "head_inverse_dropped":
        entry[48] = words[0]
    elif mutation == "head_negation_dropped":
        entry[49] = words[1]
    elif mutation == "head_inverse_swapped":
        entry[48], entry[51] = entry[51], entry[48]
    elif mutation == "head_pair_swapped":
        entry[49], entry[50] = entry[50], entry[49]
    elif mutation == "round_pair_swapped":
        for round_index in range(ROUNDS):
            low = 42 - 6 * round_index
            entry[low + 4], entry[low + 5] = entry[low + 5], entry[low + 4]
    elif mutation == "round_inverse_swapped":
        for round_index in range(ROUNDS):
            low = 42 - 6 * round_index
            entry[low + 0], entry[low + 3] = entry[low + 3], entry[low + 0]
    elif mutation == "round_negations_swapped":
        for round_index in range(ROUNDS):
            low = 42 - 6 * round_index
            entry[low + 1], entry[low + 2] = entry[low + 2], entry[low + 1]
    elif mutation == "round_order_reversed":
        plain = model(words, inverse_of)
        for round_index in range(ROUNDS):
            low = 42 - 6 * round_index
            entry[6 * round_index:6 * round_index + 6] = plain[low:low + 6]
    elif mutation == "round_base_shifted":
        plain = model(words, inverse_of)
        for round_index in range(ROUNDS):
            base = 5 + 6 * round_index
            low = 42 - 6 * round_index
            entry[low + 0] = inverse_of(words[base + 2])
            entry[low + 1] = neg(words[base + 4])
            entry[low + 2] = neg(words[base + 3])
            entry[low + 3] = inverse_of(words[base + 5])
            entry[low + 4] = words[base]
            entry[low + 5] = words[base + 1]
    elif mutation == "round_count_six":
        entry[42:48] = [0] * 6
    elif mutation == "tail_pair_swapped":
        entry[4], entry[5] = entry[5], entry[4]
    elif mutation == "tail_inverse_source":
        entry[0] = inverse_of(words[49])
    elif mutation == "tail_negation_dropped":
        entry[2] = words[50]
    elif mutation == "entry_shifted":
        entry = [0] + entry[:OUT_WORDS - 1]
    return entry


inverse_cache = {}


def run_case(exe, words):
    """Run FUN_005243e0 once over one record."""
    machine = emu.Emu(str(exe))
    source = machine.alloc(RECORD_BYTES)
    machine.mu.mem_write(source, b"".join(w.to_bytes(2, "little") for w in words))
    out = machine.alloc(GUARD + OUT_WORDS * 2 + GUARD)
    machine.mu.mem_write(out, bytes([POISON]) * (GUARD + OUT_WORDS * 2 + GUARD))
    machine.call(ADDR, ecx=source, edx=out + GUARD, limit=LIMIT)
    inverse_cache.clear()
    for word in words[:RECORD_WORDS]:
        inverse_cache[word] = inverse(machine, word)
    body = machine.read(out + GUARD, OUT_WORDS * 2)
    return {
        "eip": machine.mu.reg_read(emu.UC_X86_REG_EIP),
        "words": [int.from_bytes(body[i:i + 2], "little") for i in range(0, len(body), 2)],
        "guard": machine.read(out, GUARD) + machine.read(out + GUARD + OUT_WORDS * 2, GUARD),
        "source": machine.read(source, RECORD_BYTES),
    }


def check(exe, words, mutation):
    """Compare one run with the permutation; a list of problems, empty when they agree."""
    got = run_case(exe, words)
    if got["eip"] != emu.RET_MAGIC:
        return [f"did not return cleanly (eip {got['eip']:x})"]
    problems = []
    want = apply_mutation(words, mutation)
    if got["words"] != want:
        for index, (g, w) in enumerate(zip(got["words"], want)):
            if g != w:
                problems.append(f"word {index} got {g:#06x} want {w:#06x}")
                break
        else:
            problems.append(f"{len(got['words'])} words out, {len(want)} predicted")
    if got["guard"] != bytes([POISON]) * (GUARD * 2):
        problems.append("the guard around the output changed")
    expected_source = b"".join(w.to_bytes(2, "little") for w in words)
    if got["source"] != expected_source:
        problems.append("the source record changed")
    return problems


FIXED = [
    ("all zero", [0] * RECORD_WORDS),
    ("all one", [1] * RECORD_WORDS),
    ("counting", [i for i in range(RECORD_WORDS)]),
    ("descending", [RECORD_WORDS - i for i in range(RECORD_WORDS)]),
    ("the extremes", [0, 1, 2, 0xFFFF, 0x8000, 0x7FFF] + list(range(3, 49))),
    ("the negation edges", [0x8000, 0x8001, 0xFFFF, 0x7FFF, 0x4000] + [3] * 47),
    ("one word apart", [i if i % 2 else i + 1 for i in range(RECORD_WORDS)]),
]

MUTATIONS = (
    "head_inverse_dropped",
    "head_negation_dropped",
    "head_inverse_swapped",
    "head_pair_swapped",
    "round_pair_swapped",
    "round_inverse_swapped",
    "round_negations_swapped",
    "round_order_reversed",
    "round_base_shifted",
    "round_count_six",
    "tail_pair_swapped",
    "tail_inverse_source",
    "tail_negation_dropped",
    "entry_shifted",
)


def draw_cases(rng, count):
    """Random records."""
    out = []
    for _ in range(count):
        shape = rng.randrange(4)
        if shape == 0:
            words = [rng.randrange(1 << 16) for _ in range(RECORD_WORDS)]
        elif shape == 1:
            words = [rng.choice([0, 1, 2, 0xFFFF, 0x8000]) for _ in range(RECORD_WORDS)]
        elif shape == 2:
            step = rng.randrange(1, 8)
            words = [(i * step) & 0xFFFF for i in range(RECORD_WORDS)]
        else:
            words = [rng.randrange(0, 64) for _ in range(RECORD_WORDS)]
        out.append((f"random {len(out)}", record(words)))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    cases = [(label, record(words)) for label, words in FIXED]
    cases += draw_cases(random.Random(args.seed), max(0, args.count - len(FIXED)))
    failures = 0
    for number, (label, words) in enumerate(cases):
        problems = check(exe, words, None)
        if problems:
            failures += 1
            print(f"case {number} ({label}): " + "; ".join(problems))
    if failures:
        raise SystemExit(f"FAIL: {failures} of {len(cases)} cases")
    print(f"ok: {len(cases)} cases of FUN_005243e0 (record_882878_build)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = False
            for number, (label, words) in enumerate(cases):
                problems = check(exe, words, mutation)
                if problems:
                    print(f"caught {mutation}: case {number} ({label}): {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()