# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a61b0 (fields_move_out_and_zero) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python fields_move_out_and_zero.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a61b0

FUN_005a61b0 is a leaf (XrefsTo found nothing, measured 2026-12-05) that hands
three fields of the record in EAX out to the caller's three pointer arguments
(dword +0x18 into stack arg 1, dword +0x1c into stack arg 2, byte +0x20 into
stack arg 3), skipping any field whose value is zero and leaving that output
slot untouched. It then zeroes all three source fields in the record and
returns EAX unchanged. The struct's owner cannot be identified from this
binary; the function is described by exactly what it moves and clears.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5A61B0

REC_SIZE = 0x24          # the record needs +0x18, +0x1c and +0x20 to be valid
SENTINEL_D = 0xDEADBEEF  # an out slot's value when the source field was zero


class CaseFailure(Exception):
    pass


def check_case(machine, rec, flags, slots, eax_in):
    """One scenario: call, then compare every observable cell against the model."""
    got_eax = machine.call(ADDR, slots[0], slots[1], slots[2], regs={"EAX": eax_in}) & 0xFFFFFFFF
    want_eax = eax_in                                    # EAX is never written on this path

    v1, v2, b3 = flags["v1"], flags["v2"], flags["b3"]
    out1 = v1 if v1 else SENTINEL_D                      # zero sources leave slots untouched
    out2 = v2 if v2 else SENTINEL_D
    out3 = b3 if b3 else 0xA7

    diffs = []
    if got_eax != want_eax:
        diffs.append(f"eax {got_eax:#x}, model says {want_eax:#x}")
    if machine.r32(slots[0]) != out1:
        diffs.append(f"slot1 {machine.r32(slots[0]):#x}, model says {out1:#x}")
    if machine.r32(slots[1]) != out2:
        diffs.append(f"slot2 {machine.r32(slots[1]):#x}, model says {out2:#x}")
    got_b = int.from_bytes(machine.read(slots[2], 1), "little")
    if got_b != out3:
        diffs.append(f"slot3 byte {got_b:#x}, model says {out3:#x}")
    for field, want in ((0x18, 0), (0x1C, 0)):           # all three sources are cleared
        if machine.r32(rec + field) != want:
            diffs.append(f"rec+{field:#x} {machine.r32(rec + field):#x}, model says 0")
    got_b = int.from_bytes(machine.read(rec + 0x20, 1), "little")
    if got_b != 0:
        diffs.append(f"rec+0x20 byte {got_b:#x}, model says 0")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def scenario(machine):
    """Allocate one record and three output slots, prefilled with sentinels."""
    rec = machine.alloc(REC_SIZE)
    slots = (machine.alloc(4), machine.alloc(4), machine.alloc(1))
    machine.w32(slots[0], SENTINEL_D)
    machine.w32(slots[1], SENTINEL_D)
    machine.mu.mem_write(slots[2], bytes((0xA7,)))
    return rec, slots


def run(machine, flags):
    rec, slots = scenario(machine)
    machine.w32(rec + 0x18, flags["v1"])
    machine.w32(rec + 0x1C, flags["v2"])
    machine.mu.mem_write(rec + 0x20, bytes((flags["b3"] & 0xFF,)))
    check_case(machine, rec, flags, slots, rec)


# Fixed scenarios cover both sides of each nonzero test plus the value edges.
FIXED_CASES = [
    {"v1": 0,        "v2": 0,        "b3": 0},           # every source zero: slots untouched
    {"v1": 1,        "v2": 2,        "b3": 3},           # every source set, distinct values
    {"v1": 0,        "v2": 7,        "b3": 9},           # dword 1 zeroed only
    {"v1": 5,        "v2": 0,        "b3": 8},           # dword 2 zeroed only
    {"v1": 6,        "v2": 7,        "b3": 0},           # byte zeroed only
    {"v1": 0x80000000, "v2": 0xFFFFFFFF, "b3": 0xFF},    # high bit set: nonzero tests still take them
    {"v1": 4,        "v2": 4,        "b3": 4},           # all three the same value
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("zero_sources_still_written", "a zero source is copied out anyway"),
    ("dword2_taken_from_dword1", "the second slot is fed from the first field"),
    ("byte_source_not_cleared", "rec+0x20 keeps its value after the call"),
]


def mutated_check(machine, name, flags):
    """The model with one expectation bent; returns a mismatch description or None."""
    rec, slots = scenario(machine)
    machine.w32(rec + 0x18, flags["v1"])
    machine.w32(rec + 0x1C, flags["v2"])
    machine.mu.mem_write(rec + 0x20, bytes((flags["b3"] & 0xFF,)))

    got_eax = machine.call(ADDR, slots[0], slots[1], slots[2], regs={"EAX": rec}) & 0xFFFFFFFF

    if name == "zero_sources_still_written":
        want1, want2, want3 = flags["v1"], flags["v2"], flags["b3"]   # zeros copied as well
        want_rec_b = 0
    elif name == "dword2_taken_from_dword1":
        # only slot 2 changes source; slots 1 and 3 keep the zero-source rules
        want1 = flags["v1"] if flags["v1"] else SENTINEL_D
        want2 = flags["v1"] if flags["v1"] else SENTINEL_D
        want3 = flags["b3"] if flags["b3"] else 0xA7
        want_rec_b = 0
    else:  # byte_source_not_cleared
        want1 = flags["v1"] if flags["v1"] else SENTINEL_D
        want2 = flags["v2"] if flags["v2"] else SENTINEL_D
        want3 = flags["b3"] if flags["b3"] else 0xA7                  # slot untouched when source zero
        want_rec_b = flags["b3"]                                     # rec+0x20 expected to keep its value

    got1 = machine.r32(slots[0])
    got2 = machine.r32(slots[1])
    got3 = int.from_bytes(machine.read(slots[2], 1), "little")
    got_rec_b = int.from_bytes(machine.read(rec + 0x20, 1), "little")

    mismatches = []
    if got_eax != rec:
        mismatches.append(f"eax {got_eax:#x}")
    if got1 != want1:
        mismatches.append(f"slot1 {got1:#x} vs {want1:#x}")
    if got2 != want2:
        mismatches.append(f"slot2 {got2:#x} vs {want2:#x}")
    if got3 != want3:
        mismatches.append(f"slot3 {got3:#x} vs {want3:#x}")
    if got_rec_b != want_rec_b:
        mismatches.append(f"rec+0x20 {got_rec_b:#x} vs {want_rec_b:#x}")
    return None if not mismatches else "; ".join(mismatches)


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
        cases.append({"v1": rng.choice((0, 1, 0x7FFFFFFF, 0x80000000, rng.randrange(0, 1 << 32))),
                      "v2": rng.choice((0, 1, 7, rng.randrange(0, 1 << 32))),
                      "b3": rng.choice((0, 1, 0x7F, 0xFF, rng.randrange(0, 256)))})

    for case_index, flags in enumerate(cases):
        try:
            run(machine, flags)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, flags in enumerate(FIXED_CASES):
            if mutated_check(machine, name, flags) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()