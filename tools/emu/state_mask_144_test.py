# SPDX-License-Identifier: GPL-3.0-or-later
r"""One state of the bit set at data tables +0x144, on game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_mask_144_test.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0063a6b0

FUN_0063a6b0 (`0x63a6b0..0x63a6e6`, 57 bytes, stdcall, one stack argument,
`RET 4`) is called once, from `FUN_0056e970` at `0x56eb25`, which tests the
answer against zero:

- The stack argument is a state index, compared as a signed dword against
  the count at `[[0x744304] + 0xc4]`: negative, or at or above the count,
  returns 0.
- Otherwise it returns the word at `[[0x744304] + 0x144] + (state >> 5) * 4`
  masked by the table at `0x6ce268` (entry `i` is `1 << i`, read at
  `state & 0x1f`). The answer is the masked bit itself, `1 << (state & 31)`
  or 0, never normalised to 1.

This is the single-state form of the set `FUN_0063a690` / `FUN_0063a130`
walk, and the `+0x144` twin of `FUN_0063a460` (`state_bit_test`, at
`+0xfc`).

## The oracle

The function runs as game.exe wrote it; it touches no callee, so nothing is
hooked. The data-tables pointer at `0x744304`, its count and set pointer,
and the set words come from the case. Fixed cases cover the negative and
upper bounds, a zero count, a negative count, and a bit set in the first,
middle and last word; random cases re-roll all of it. `--mutation-check`
plants defects in the model: `negative_clamped`, `upper_bound_inclusive`,
`word_unmasked`, `word_index_wrong` and `mask_bit_flipped`.

No MPQs are read. Every other oracle only hooked `FUN_0063a6b0` returning
0; this one runs it for real.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu

FUNC = 0x63A6B0                  # the +0x144 single-state test
TABLES_PTR = 0x744304            # pointer to the data tables
COUNT_OFF = 0xC4                 # the state count (signed)
SET_OFF = 0x144                  # the bit set, word per 32 states
MASK_TABLE = 0x6CE268            # entry i = 1 << i


def _u32(value):
    return value & 0xFFFFFFFF


def _s32(value):
    return value - 0x100000000 if value & 0x80000000 else value


def word_at(words, index):
    """The set word at index, 0 past the case's words (the memory is zero-filled)."""
    return words[index] if 0 <= index < len(words) else 0


def expected(case, mutation=None):
    """The masked bit, or 0 out of range."""
    count, state, words = case["count"], case["state"], case["words"]
    if state < 0:
        if mutation != "negative_clamped":
            return 0
        state = 0
    if state > count or (mutation != "upper_bound_inclusive" and state == count):
        return 0
    word_index = (state & 0x1F) if mutation == "word_index_wrong" else (state >> 5)
    bit = state & 0x1F
    if mutation == "mask_bit_flipped":
        bit ^= 1
    if mutation == "word_unmasked":
        return word_at(words, word_index)
    return word_at(words, word_index) & (1 << bit)


def fixed_cases():
    """The bounds, a zero and a negative count, and bits in each word."""
    def case(count, state, words):
        return {"count": count, "state": state, "words": words}

    return [
        case(64, 0, [0x1, 0x0]),                    # first bit set
        case(64, 1, [0x1, 0x0]),                    # neighbouring bit clear
        case(64, 31, [0x80000000, 0x0]),            # last bit of word 0
        case(64, 32, [0x0, 0x1]),                   # first bit of word 1
        case(64, 63, [0x0, 0x80000000]),            # last bit of word 1
        case(64, 64, [0xFFFFFFFF, 0xFFFFFFFF]),     # at the count
        case(64, 65, [0xFFFFFFFF, 0xFFFFFFFF]),     # above the count
        case(64, -1, [0xFFFFFFFF, 0xFFFFFFFF]),     # negative
        case(64, -2147483648, [0xFFFFFFFF, 0xFFFFFFFF]),  # most negative
        case(0, 0, []),                             # zero count
        case(-1, 0, [0x1]),                         # negative count
        case(33, 32, [0x0, 0x4]),                   # bit 2 of word 1, count 33
        case(33, 33, [0xFFFFFFFF, 0xFFFFFFFF]),     # at the count, 33
    ]


def random_case(rng):
    count = rng.choice((0, 1, 31, 32, 33, 63, 64, 65, 96, 128, -1, rng.randrange(-2, 129)))
    width = max(0, (count + 31) // 32) + 1 if count > 0 else 1
    state = rng.choice((count - 1, count, count + 1, -1, 0, 1, 31, 32,
                        rng.randrange(-2, max(2, count + 3))))
    return {"count": count, "state": state, "words": [rng.randrange(1 << 32) for _ in range(width)]}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    tables = rig.tables
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(tables + COUNT_OFF, _u32(one["count"]))
        for slot in range(len(one["words"]) + 2):
            machine.w32(rig.set_array + slot * 4, one["words"][slot] if slot < len(one["words"]) else 0)
        got = machine.call(FUNC, _u32(one["state"]))
        want = expected(one, mutation)
        if got != want:
            return (f"case {number}: state {one['state']} with count {one['count']} and "
                    f"words {[hex(w) for w in one['words']]} gives {got:#x}, the model says {want:#x}")
    return None


MUTATIONS = [
    "negative_clamped",       # a negative state reads word 0 instead of returning 0
    "upper_bound_inclusive",  # the state at the count is accepted
    "word_unmasked",          # the whole word is returned, not the masked bit
    "word_index_wrong",       # the word is picked by state & 31 instead of state >> 5
    "mask_bit_flipped",       # the mask is the neighbouring bit
]


class Rig:
    """A data-tables block with its count and bit set, for FUN_0063a6b0."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.tables = self.machine.alloc(0x150)
        self.set_array = self.machine.alloc(0x1000)
        self.machine.w32(TABLES_PTR, self.tables)
        self.machine.w32(self.tables + SET_OFF, self.set_array)
        # The mask table is game.exe's own data; check it once, up front.
        got = [self.machine.r32(MASK_TABLE + 4 * i) for i in range(32)]
        if got != [1 << i for i in range(32)]:
            raise RuntimeError(f"0x{MASK_TABLE:x} is not the 1 << i mask table: {[hex(v) for v in got]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} state mask +0x144 cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
