# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0063a2f0 (word_bitmap_bit_unchecked) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python word_bitmap_bit_unchecked.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0063a2f0

FUN_0063a2f0 is a leaf (XrefsTo found nothing, measured 2026-12-05) and the
unguarded sibling of FUN_0063a270: one stack index (ret 4), then word i>>5 of
the flat dword array whose base sits at [data tables + 0xd4], ANDed with the
mask-table dword at 0x6ce268 selected by i&31 (stock contents are powers of
two). There is no range check here, so a negative index reads below the base
through the arithmetic shift. The oracle scripts the pointer global, the base
and both arrays itself, and biases the base so the function's key arithmetic
lands on scripted slots for negative indices too.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x63A2F0

PTR_TABLES = 0x744304      # global holding the pointer to the data-tables struct
BASE_OFF = 0xD4            # pointer to the flat dword bitmap array (no count check)
MASK_TABLE = 0x6CE268      # 32 dwords; stock contents are powers of two
FILL = 0xA5A5A5A5          # unwritten slot value, identical in memory and model
MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def write_word(machine, addr, value):
    machine.mu.mem_write(addr, (value & MASK32).to_bytes(4, "little"))


def stock_mask(bit):
    return 1 << (bit & 31)          # the shape of the real mask table


def mask_values(case):
    """The 32 dwords scenario() leaves at the mask table."""
    masks = [stock_mask(bit) for bit in range(32)]
    for bit, value in case.get("masks", {}).items():
        masks[bit] = value & MASK32
    return masks


def region_bounds(case):
    """Word-key span covering everything the real code and the bends can read."""
    key = case["index"] >> 5                    # Python >> floors, matching SAR
    return min(key, 0) - 2, max(key, 7) + 2


def scenario(machine, case):
    """Script the tables pointer, the bitmap and the mask table."""
    tb = machine.alloc(0xE0)                       # stand-in data-tables struct
    lo, hi = region_bounds(case)
    flat = machine.alloc((hi - lo + 1) * 4)
    machine.mu.mem_write(
        flat, (FILL & MASK32).to_bytes(4, "little") * (hi - lo + 1))
    for key, value in case["words"].items():
        write_word(machine, flat + (key - lo) * 4, value)

    machine.mu.mem_write(
        MASK_TABLE, b"".join((v & MASK32).to_bytes(4, "little") for v in mask_values(case)))

    # The function reads [base + (i>>5)*4]; bias the base so key k lands on our slot.
    write_word(machine, tb + BASE_OFF, flat - lo * 4)
    write_word(machine, PTR_TABLES, tb)
    return flat, (hi - lo + 1) * 4


def model_expect(case):
    """Return value the stock code must produce: built from inputs only."""
    index = case["index"]
    word = case["words"].get(index >> 5, FILL)     # floors for negatives, like SAR
    mask = case.get("masks", {}).get(index & 31, stock_mask(index))
    return (word & mask) & MASK32


def mutated_expect(name, case):
    """What a bent model would expect; each bend must diverge on some fixed case."""
    index = case["index"]
    word_key = index >> 5 if name != "absolute_index_treated_as_positive" else abs(index) >> 5
    word = case["words"].get(word_key, FILL)
    mask_slot = (index >> 5) & 31 if name == "mask_bit_from_word_index" else index & 31
    mask = case.get("masks", {}).get(mask_slot, stock_mask(index))
    result = (word & mask) & MASK32
    if name == "or_instead_of_and":
        result = (word | mask) & MASK32
    return result


def check_case(machine, case):
    flat, span = scenario(machine, case)
    snapshot_flat = bytes(machine.read(flat, span))    # what the script left there
    snapshot_masks = bytes(machine.read(MASK_TABLE, 128))
    want = model_expect(case)                      # before the call, from inputs only
    got = machine.call(ADDR, case["index"]) & MASK32

    diffs = []
    if got != want:
        diffs.append(f"returned {got:#x}, model says {want:#x}")
    after_flat = bytes(machine.read(flat, span))
    if after_flat != snapshot_flat:
        diffs.append("the flat bitmap region was modified")
    after_masks = bytes(machine.read(MASK_TABLE, 128))
    if after_masks != snapshot_masks:
        diffs.append("the mask table at 0x6ce268 was modified")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def random_case(rng):
    index = rng.randrange(-96, 320)
    top = max(index >> 5, 7)
    words = {key: rng.choice((0, 1, -1, 0x80000000, rng.randrange(-(1 << 31), 1 << 31)))
             for key in range(-2, top + 2)}
    masks = {}
    if rng.random() < 0.2:
        for _ in range(rng.randrange(1, 4)):
            masks[rng.randrange(32)] = rng.randrange(1 << 32)
    return {"index": index, "words": words, "masks": masks}


# Fixed scenarios: negative indices through the arithmetic shift, word-boundary
# bits, and values chosen so each plausible bend below returns something else.
FIXED_CASES = [
    {"index": -32,                    # reads base-4; a bend on |i| lands at word 1 (zero)
     "words": {-1: 0xDEADBEEF, 1: 0}, "masks": {}},
    {"index": -1,                     # word key -1 still (floored shift)
     "words": {-1: 0x12345678}, "masks": {31: 0x40000000}},
    {"index": 0,                      # first slot of the bitmap
     "words": {0: 0xFFFFFFFE}, "masks": {}},
    {"index": 32,                     # first bit of word 1 (mask slot differs from word key)
     "words": {1: 0x00000004}, "masks": {}},
    {"index": 64,                     # word 2, bit 0; mask slot from the word diverges
     "words": {2: 0x00000004}, "masks": {}},
    {"index": 4,                      # word 0 bit 4: AND gives 0, OR would not
     "words": {0: 0x0000000F}, "masks": {}},
    {"index": 31,                     # last bit of word 0 (mask 1<<31)
     "words": {0: 0xFFFFFFFF}, "masks": {}},
    {"index": 95,                     # word 2 bit 31 with a scripted two-bit mask slot
     "words": {2: 0xC0000000}, "masks": {31: 0xC0000000}},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("absolute_index_treated_as_positive", "a negative index is read at |i| instead of i>>5"),
    ("mask_bit_from_word_index", "the mask slot comes from i>>5 instead of i&31"),
    ("or_instead_of_and", "the word and the mask are ORed instead of ANDed"),
]


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; mismatch or None."""
    scenario(machine, case)
    got = machine.call(ADDR, case["index"]) & MASK32
    want = mutated_expect(name, case)
    return None if got == want else f"returned {got:#x}, bent model says {want:#x}"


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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(FIXED_CASES):
            if mutated_check(machine, name, case) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()