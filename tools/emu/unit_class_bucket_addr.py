# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00540b70 (unit_class_bucket_addr) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_class_bucket_addr.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540b70

FUN_00540b70 takes an encoded index in EAX, an index in ECX and a pointer on the
stack (RET with a 0x4 cleanup). With no callers and no pointer references found
(XrefsTo empty and a byte scan of game.exe for the address, measured 2026-12-05)
its purpose is unconfirmed; the shape matches the event-list family documented in
game-frontier.md: ECX indexes the dword table at 0x6e0b9c (unit type to class),
the class strides by sixty-four four-byte slots, and the base comes from
[[p2 + 0xb8]] plus a 0x504 offset.

The index decode in EAX is literal: -1 returns null; otherwise only bit 31 and
the low six bits survive the mask. When bit 31 is set the value decodes to
v - 64 for v >= 1 while v = 0 stays zero, a quirk no clean wraparound scheme
would produce.

The oracle patches a few class-table entries (restoring them afterwards),
builds the fake pointer chain on the heap, and compares the real code against an
independent model that mirrors the instruction sequence step by step, including
the 32-bit wraps. `--mutation-check` plants one defect in the model per run;
every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x540B70

CLASS_TABLE = 0x6E0B9C      # unit type -> class dwords (event lists, game-frontier.md)
PATCHED = 16                # table entries the oracle overrides and restores


class CaseFailure(Exception):
    pass


def model(base_value, eax, class_value, mutation=None):
    """Independent Python mirror of FUN_00540b70 for one (EAX, class value)
    pair; returns the full 32-bit result. `mutation` plants one defect; the
    real code must not match it."""
    if eax == 0xFFFFFFFF and mutation != "no_null_check":
        return 0
    decoded = eax & (0x8000003F if mutation != "no_low_six_mask" else 0xFFFFFFFF)
    if (decoded & 0x80000000) and mutation != "negative_branch_skipped":
        v = decoded & 0x3F
        if v == 0:
            decoded = -64 if mutation == "v_zero_gives_minus64" else 0
        else:
            decoded = v - 64
    return (base_value + 0x504 + (class_value * 64 + decoded) * 4) & 0xFFFFFFFF


def compare(machine, table_values, base_value, p2_value, eax, class_index, mutation):
    """One (EAX, ECX) pair through the real code and the model."""
    got_ret = machine.call(ADDR, p2_value, ecx=class_index, regs={"EAX": eax}, limit=10_000) & 0xFFFFFFFF

    if mutation == "class_index_off_by_one":
        class_value = table_values[class_index + 1]
    else:
        class_value = table_values[class_index]
    want_ret = model(base_value, eax, class_value, mutation=mutation)

    if got_ret != want_ret:
        raise CaseFailure(f"eax={eax:#x}, ecx={class_index}: return = {got_ret:#x}, want {want_ret:#x}")


FIXED_CASES = [
    # (eax, class index into the patched table)
    (0xFFFFFFFF, 0),        # -1 returns null before anything else
    (5, 1),                 # plain small index
    (0x80000005, 2),        # flagged: decodes to v - 64
    (0x80000000, 3),        # flagged with v = 0 stays zero, the quirk
    (0x1234, 4),            # high bits dropped by the mask, index lands at 0x34
    (0x7FFFFFFF, 5),        # maximum unflagged index through the mask (63)
]

MUTATIONS = [
    "no_null_check",             # -1 flows into the normal path
    "negative_branch_skipped",   # flagged values stay as the masked positive
    "no_low_six_mask",           # EAX used without keeping only bits 0..5
    "v_zero_gives_minus64",      # the "obvious" wraparound for v = 0
    "class_index_off_by_one",    # class read from table[index + 1]
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=13)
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
    saved_table = machine.read(CLASS_TABLE, PATCHED * 4)
    try:
        # Patched class values keep neighbours distinct so an off-by-one index shows up.
        test_values = [(i * 7 + 3) & 0x3F for i in range(PATCHED)]
        machine.mu.mem_write(CLASS_TABLE, b"".join(v.to_bytes(4, "little") for v in test_values))

        base_value = machine.alloc(64 * 8)          # the fake slot array base
        p2_value = machine.alloc(0xC0)              # p2 with a pointer at +0xb8
        machine.mu.mem_write(p2_value + 0xB8, (base_value).to_bytes(4, "little"))

        rng = random.Random(args.seed)
        cases = list(FIXED_CASES)
        while len(cases) < args.count:
            pick = rng.random()
            if pick < 0.15:
                eax = 0xFFFFFFFF
            elif pick < 0.45:
                eax = (rng.randrange(64) << 31) | rng.randrange(64)      # flagged
            elif pick < 0.7:
                eax = rng.randrange(64)                                   # plain small index
            else:
                eax = rng.randrange(0x100000000)                          # arbitrary

            cases.append((eax, rng.randrange(PATCHED)))

        for case_index, (eax, class_index) in enumerate(cases):
            try:
                compare(machine, test_values, base_value, p2_value, eax, class_index, None)
            except CaseFailure as e:
                raise SystemExit(f"case {case_index}: FAIL: {e}") from None
        print(f"{len(cases)} cases ok")

        if not args.mutation_check:
            return

        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for case_index, (eax, class_index) in enumerate(FIXED_CASES):
                try:
                    compare(machine, test_values, base_value, p2_value, eax, class_index, mutation)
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
    finally:
        machine.mu.mem_write(CLASS_TABLE, saved_table)


if __name__ == "__main__":
    main()