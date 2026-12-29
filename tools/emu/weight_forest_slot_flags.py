# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041d9e0 (weight_forest_slot_flags_put) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python weight_forest_slot_flags.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d9e0

FUN_0041d9e0 answers EAX (75 bytes, 0x41d9e0..0x41da2b), thiscall with the
record in ECX and two stack words (RET 8): a Storm bit writer pointer and a
buffer slot index. Its only caller is FUN_0041f850 (game-calls.tsv). The
slot at `record + 0x306c + idx*4` holds a node of the weight-forest record
(weight-forest-build.md: nodes keep children at `+0x10` and `+0x14`). Measured
body:

1. EAX = idx; ECX = `[record + idx*4 + 0x306c]`, the slot's node; then EAX =
   `[node + 0x10]`, the chain head, or 0 for an empty chain.
2. Over the `+0x10` chain it keeps EDI as a count and packs one bit per node
   into ESI: the first comparison is against the slot's own node, every later
   one against the previous node on the chain, and the bit is 1 when
   `[node + 0x14]` differs from what it was compared with. The accumulator
   shifts left by one per step (`OR EDX, ECX*2`), so the first node's flag
   ends up highest.
3. `storm_bits_put` (FUN_0041d950) takes the writer in ECX and pushes the
   count then the mask; its EAX lands untouched in the return.

## The oracle

Each case plants the record, the slot entry and a chain whose per-node
equality pattern the case names, hooks `storm_bits_put` to answer
`mask * 2654435761 + count` (a fold of both arguments, so either model fault
shows in EAX), and compares EAX, EIP and ESP against a model computed from
the equality pattern. Mutants `first_against_zero`, `comparison_inverted`,
`bits_no_shift`, `bits_first_at_lsb`, `count_short_by_one` and
`put_return_swapped` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41D9E0
NAME = "weight_forest_slot_flags_put"
BITS_PUT = 0x41D950           # storm_bits_put: ECX writer, value mask, count
RECORD_SIZE = 0x3488          # the weight-forest record block
SLOT_BASE = 0x306C            # the buffer of slot entries inside it
JUNK = 0xF0000000             # a +0x14 value no heap address can reach
LIMIT = 4000                  # forty nodes walk at ten instructions each
FOLD_MULTIPLIER = 2654435761  # the hooked put folds mask and count with these
STOCK = ("55" "8bec" "8b450c" "8b8c816c300000" "8b4110" "56" "57" "33f6"
         "33ff" "85c0" "7421" "8d9b00000000" "33d2" "394814" "8d0c36"
         "0f95c2" "83c701" "0bd1" "8bc8" "8b4010" "85c0" "8bf2" "75e5"
         "8b4d08" "57" "56" "e82bffffff" "5f" "5e" "5d" "c20800")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants a record and hooks the bit writer."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.writer = machine.alloc(0x20)
        machine.hook(BITS_PUT, lambda current:
                     (current.arg(0) * FOLD_MULTIPLIER + current.arg(1)) & 0xFFFFFFFF,
                     2)

    def run(self, case):
        (seed, idx, equality_bits) = case
        machine = self.machine
        record = machine.alloc(RECORD_SIZE)
        entry = machine.alloc(0x20)
        machine.w32(record + SLOT_BASE + idx * 4, entry)
        previous = entry
        for position, equal in enumerate(equality_bits):
            node = machine.alloc(0x20)
            machine.w32(node + 0x10, 0)
            machine.w32(node + 0x14,
                        previous if equal else (JUNK | (position * 0x10)))
            machine.w32(previous + 0x10, node)
            previous = node
        result = machine.call(ADDR, self.writer, idx, ecx=record, limit=LIMIT)
        return {"eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def model(rig, case, mutation=None):
    """What FUN_0041d9e0 should answer: the packed flags folded through put."""
    (seed, idx, equality_bits) = case
    mask, count = 0, 0
    for position, equal in enumerate(equality_bits):
        if mutation == "first_against_zero" and position == 0:
            actual_match = False           # the first flag compares against 0
        elif mutation == "comparison_inverted":
            actual_match = not equal
        else:
            actual_match = equal
        bit = int(not actual_match)
        if mutation == "bits_no_shift":
            mask |= bit
        elif mutation == "bits_first_at_lsb":
            mask |= bit << position
        else:
            mask = ((mask << 1) & 0xFFFFFFFF) | bit
        count += 1
    if mutation == "count_short_by_one" and count > 0:
        count -= 1
    fold = (mask * FOLD_MULTIPLIER + count) & 0xFFFFFFFF
    if mutation == "put_return_swapped":
        fold = (count * FOLD_MULTIPLIER + mask) & 0xFFFFFFFF
    return {"eax": fold,
            "eip": emu.RET_MAGIC,
            # RET 8 pops the two words; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(seed, idx, equality_bits): one per comparison rule and packing order."""
    return [
        (0, 0x100, ()),                      # an empty chain: put(0, 0)
        (1, 0x100, (1,)),                    # a lone differing node
        (2, 0x100, (0,)),                    # a lone node equal to the slot entry
        (3, 0x100, (1, 0)),                  # differ then match the previous
        (4, 0x100, (0, 1)),                  # match then differ
        (5, 0x100, (1, 1, 0)),               # three nodes: packing order shows
        (6, 0x100, (0, 1, 1)),
        (7, 0x101, (1, 0) * 20),             # forty nodes: the mask wraps past 32
    ]


def random_case(rng):
    length = rng.choice((0, 1, 2, 3, 5, 8, 40))
    return (rng.getrandbits(16), rng.choice((0x100, 0x101, 0x102)),
            tuple(rng.choice((0, 1)) for _ in range(length)))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("first_against_zero", "comparison_inverted", "bits_no_shift",
             "bits_first_at_lsb", "count_short_by_one", "put_return_swapped")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()