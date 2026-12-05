# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00552f30 (unit_hash_slot_ptr) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_hash_slot_ptr.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00552f30

FUN_00552f30 sits in the unit hash-chain family: FUN_00553060
(unit_list_insert_point) and FUN_005530f0 (unit_hash_unlink) walk the same
structure. It takes a type index in ECX, an id-like value in EAX and an offset
on the stack (RET with a 0x4 cleanup) and returns table[type] + (id & 0x7f)*4 +
offset for types below five, or null otherwise; XrefsTo finds no callers
(measured 2026-12-05), so this oracle verifies the address arithmetic directly.

The table at 0x6e10e0 holds five dwords (five observed base values); entry five
is zero in the shipped image but the unsigned type check excludes it before any
read. The oracle reads those bases from memory once, then exercises both sides
of the type comparison, the id mask and a wrapping stack offset against an
independent model that mirrors the instruction sequence with 32-bit wraps.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x552F30

HASH_TABLE = 0x6E10E0       # unit hash chain bases, dwords
SLOTS = 5                   # types the real code accepts (unsigned below five)
BASES_READ = SLOTS + 3      # extra entries keep mutation indexing in range


class CaseFailure(Exception):
    pass


def read_bases(machine):
    return [int.from_bytes(machine.read(HASH_TABLE + i * 4, 4), "little") for i in range(BASES_READ)]


def model(bases, ecx_type, eax_id, offset, mutation=None):
    """Independent Python mirror of FUN_00552f30; returns the full 32-bit result."""
    if (ecx_type & 0xFFFFFFFF) >= (SLOTS + 1 if mutation == "type_limit_inclusive" else SLOTS):
        return 0
    index = eax_id & (0x7F if mutation != "mask_ff" else 0xFF)
    scale = 8 if mutation == "scale_8" else 4
    base = bases[ecx_type + 1] if mutation == "base_off_by_one_entry" else bases[ecx_type]
    addend = offset if mutation != "addend_ignored" else 0
    return (base + index * scale + addend) & 0xFFFFFFFF


def compare(machine, bases, ecx_type, eax_id, offset, mutation):
    """One input triple through the real code and the model."""
    got_ret = machine.call(ADDR, offset, ecx=ecx_type, regs={"EAX": eax_id}, limit=10_000) & 0xFFFFFFFF
    want_ret = model(bases, ecx_type, eax_id, offset, mutation=mutation)
    if got_ret != want_ret:
        raise CaseFailure(f"type={ecx_type:#x}, id={eax_id:#x}, off={offset:#x}: "
                          f"return = {got_ret:#x}, want {want_ret:#x}")


FIXED_CASES = [
    # (type, id, stack offset)
    (0, 1, 0),               # first table entry, plain slot
    (4, 3, 8),               # last in-range type with an offset
    (5, 3, 8),               # one past the limit: null before any read
    (0xFFFFFFFF, 7, 0),      # huge unsigned type also yields null
    (2, 0x1281, 0),          # high bits dropped and bit seven visible: mask width shows
    (3, 0x40, 0xFFFFFFFC),   # offset that wraps the address around zero
]

MUTATIONS = [
    "mask_ff",                  # id mask widened to eight bits
    "type_limit_inclusive",     # type five treated as in range
    "scale_8",                  # slot stride doubled
    "base_off_by_one_entry",    # base read from the next table entry
    "addend_ignored",           # stack offset dropped from the sum
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--count", type=int, default=200)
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
    bases = read_bases(machine)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        type_ = rng.randrange(SLOTS + 3)      # includes the rejected types
        id_ = rng.randrange(0x10000)
        offset = rng.randint(-0x100, 0x100) & 0xFFFFFFFF
        cases.append((type_, id_, offset))

    for case_index, (type_, id_, offset) in enumerate(cases):
        try:
            compare(machine, bases, type_, id_, offset, None)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")
    if not args.mutation_check:
        return

    uncaught = []
    for mutation in MUTATIONS:
        caught_at = None
        for case_index, (type_, id_, offset) in enumerate(FIXED_CASES):
            try:
                compare(machine, bases, type_, id_, offset, mutation)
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