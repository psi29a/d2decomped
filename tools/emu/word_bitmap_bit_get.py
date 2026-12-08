# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0063a270 (word_bitmap_bit_get) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python word_bitmap_bit_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0063a270

FUN_0063a270 is a leaf (XrefsTo found nothing, measured 2026-12-05) that tests
bit i of a dword bitmap held at [data tables + 0xdc]. The index arrives as one
stack dword and the callee cleans it (ret 4). Guards: signed index below 0, or
at or past the count at [0x744304]+0xc4 (the States.txt-shaped row count that
collision.md documents), returns 0. Otherwise it reads word i>>5 of the flat
dword array whose base sits at [data tables]+0xdc, then ANDs with a dword of
the mask table at 0x6ce268 selected by i&31; the stock image holds that table
as powers of two (verified in the booted image and documented in collision.md).
The oracle scripts the pointer global, the count, the base and both arrays it
reads itself, so every value comes from this test rather than from a boot.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x63A270

PTR_TABLES = 0x744304      # global holding the pointer to the data-tables struct
COUNT_OFF = 0xC4           # signed bound; index >= this (or < 0) returns 0
BASE_OFF = 0xDC            # pointer to the flat dword bitmap array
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
    lo = min(min(case["words"]), 0) - 1
    hi = max(max(case["words"]), 7) + 1
    return lo, hi                  # dword keys [lo, hi], both ends included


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
    write_word(machine, tb + COUNT_OFF, case["count"])
    write_word(machine, tb + BASE_OFF, flat - lo * 4)
    write_word(machine, PTR_TABLES, tb)
    return flat, (hi - lo + 1) * 4


def model_expect(case):
    """Return value the stock code must produce: built from inputs only."""
    index = case["index"]
    if index < 0 or index >= case["count"]:
        return 0
    word = case["words"].get(index >> 5, FILL)     # index in range here, so no negative keys
    mask = case.get("masks", {}).get(index & 31, stock_mask(index))
    return (word & mask) & MASK32


def mutated_expect(name, case):
    """What a bent model would expect; each bend must diverge on some fixed case."""
    index = case["index"]
    count = case["count"]
    if name == "upper_guard_ignored":              # only the negative guard remains
        passes = index >= 0
    elif name == "negative_guard_ignored":         # only the upper guard remains
        passes = index < count
    else:                                          # mask_bit_from_word_index: guards unchanged
        passes = 0 <= index < count
    if not passes:
        return 0
    word = case["words"].get(index >> 5, FILL)
    if name == "mask_bit_from_word_index":
        mask = case.get("masks", {}).get(index >> 5, stock_mask(index >> 5))
    else:
        mask = case.get("masks", {}).get(index & 31, stock_mask(index))
    return (word & mask) & MASK32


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
    count = rng.choice((0, 1, 2, 5, 32, 64, 96, rng.randrange(0, 128)))
    if count > 0 and rng.random() < 0.8:
        index = rng.randrange(count)               # success path most of the time
    else:
        index = rng.choice((count, count + 1, -1, -2, -32, 0x7FFFFFFF)) if count > 0 \
            else rng.choice((-1, -2, 1, 2))
    top = max(count >> 5, 3)          # rejected extremes stay unscripted (FILL)
    words = {key: rng.choice((0, 1, -1, 0x80000000, rng.randrange(-(1 << 31), 1 << 31)))
             for key in range(-1, top + 2)}
    masks = {}
    if rng.random() < 0.2:
        for _ in range(rng.randrange(1, 4)):
            masks[rng.randrange(32)] = rng.randrange(1 << 32)
    return {"count": count, "index": index, "words": words, "masks": masks}


# Fixed scenarios: guard edges on both sides, word-boundary bits, and values
# chosen so each plausible bend below returns something different.
FIXED_CASES = [
    {"count": 64, "index": -1,                    # negative side of the guards; flat[-4] scripted
     "words": {-1: 0x80000000}, "masks": {}},
    {"count": 64, "index": 0,                     # first element in range
     "words": {0: 0xFFFFFFFE}, "masks": {}},
    {"count": 64, "index": 31,                    # last bit of word 0 (mask 1<<31)
     "words": {0: 0xFFFFFFFF}, "masks": {}},
    {"count": 64, "index": 32,                    # first bit of word 1 (crosses the word boundary)
     "words": {1: 0x0000000F}, "masks": {}},
    {"count": 64, "index": 64,                    # index == count: upper guard side
     "words": {2: 0x00000007}, "masks": {}},
    {"count": 65, "index": 64,                    # one past the old bound but in range now
     "words": {2: 0x00000004}, "masks": {}},
    {"count": 96, "index": 95,                    # last valid element of a multi-word bitmap
     "words": {2: 0xDEADBEEF}, "masks": {}},
    {"count": 32, "index": 29,                    # scripted mask slot 29 differs from the stock power of two
     "words": {0: 0x60000000}, "masks": {29: 0x40000000}},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("upper_guard_ignored", "index == count reads a word instead of returning 0"),
    ("negative_guard_ignored", "index == -1 reads flat[-4] instead of returning 0"),
    ("mask_bit_from_word_index", "the mask slot comes from i>>5 instead of i&31"),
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