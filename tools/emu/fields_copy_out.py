# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a6230 (fields_copy_out) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python fields_copy_out.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a6230

FUN_005a6230 is a leaf (XrefsTo found nothing, measured 2026-12-05) that copies
three fields of the record in ECX out unconditionally: dword +0x18 into the
pointer in EDX, dword +0x1c into the first stack pointer, byte +0x20 into the
second (ret 8). Unlike its same-layout sibling FUN_005a61b0 it performs no
zero test and leaves the record itself untouched. EAX is left holding the
first stack pointer's value with no set return; Ghidra types the call void.
The struct's owner cannot be identified from this binary.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5A6230

REC_SIZE = 0x24          # the record needs +0x18, +0x1c and +0x20 to be valid
SENTINEL_D = 0xDEADBEEF  # an out slot's value before the call


class CaseFailure(Exception):
    pass


def scenario(machine):
    """Allocate one record and three output slots, prefilled with sentinels."""
    rec = machine.alloc(REC_SIZE)
    out1, out2, out3 = machine.alloc(4), machine.alloc(4), machine.alloc(1)
    for slot in (out1, out2):
        machine.w32(slot, SENTINEL_D)
    machine.mu.mem_write(out3, bytes((0xA7,)))
    return rec, (out1, out2, out3)


def read_cell(machine, slots, rec):
    """The six observable cells: three output slots and the record's source fields."""
    got_b = int.from_bytes(machine.read(slots[2], 1), "little")
    rec_d = (machine.r32(rec + 0x18), machine.r32(rec + 0x1C))
    rec_b = int.from_bytes(machine.read(rec + 0x20, 1), "little")
    return {
        "out1": machine.r32(slots[0]),
        "out2": machine.r32(slots[1]),
        "out3": got_b,
        "rec18": rec_d[0],
        "rec1c": rec_d[1],
        "rec20": rec_b,
    }


def run(machine, flags):
    """Call once and compare every observable cell against the model."""
    rec, slots = scenario(machine)
    machine.w32(rec + 0x18, flags["v1"])
    machine.w32(rec + 0x1C, flags["v2"])
    machine.mu.mem_write(rec + 0x20, bytes((flags["b3"] & 0xFF,)))

    machine.call(ADDR, slots[1], slots[2], ecx=rec, edx=slots[0])
    got = read_cell(machine, slots, rec)

    want = {"out1": flags["v1"], "out2": flags["v2"], "out3": flags["b3"] & 0xFF,
            "rec18": flags["v1"], "rec1c": flags["v2"], "rec20": flags["b3"] & 0xFF}
    diffs = [f"{k} {got[k]:#x}, model says {want[k]:#x}" for k in want if got[k] != want[k]]
    if diffs:
        raise CaseFailure("; ".join(diffs))


# Fixed scenarios cover each field copied as zero, plus value edges and distinct values.
FIXED_CASES = [
    {"v1": 0, "v2": 0, "b3": 0},                    # every source zero: zeros are still copied out
    {"v1": 1, "v2": 2, "b3": 3},                    # every source set, distinct values
    {"v1": 0, "v2": 7, "b3": 9},                    # first dword zero only
    {"v1": 5, "v2": 0, "b3": 8},                    # second dword zero only
    {"v1": 6, "v2": 7, "b3": 0},                    # byte zero only
    {"v1": 0x80000000, "v2": 0xFFFFFFFF, "b3": 0xFF},  # high bit set: copied without any test
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("zero_fields_skipped",        "a zero source leaves its output slot untouched"),
    ("dword2_taken_from_dword1",   "the second output gets the first field's value"),
    ("sources_zeroed_after_copy",  "the record's fields are cleared by the copy"),
]


def mutated_expect(name, flags):
    """The cell map a bent model would expect; the real code must diverge."""
    if name == "zero_fields_skipped":
        want = {"out1": flags["v1"] or SENTINEL_D,
                "out2": flags["v2"] or SENTINEL_D,
                "out3": (flags["b3"] & 0xFF) or 0xA7}
    elif name == "dword2_taken_from_dword1":
        want = {"out1": flags["v1"], "out2": flags["v1"], "out3": flags["b3"] & 0xFF}
    else:  # sources_zeroed_after_copy
        want = {"out1": flags["v1"], "out2": flags["v2"], "out3": flags["b3"] & 0xFF,
                "rec18": 0, "rec1c": 0, "rec20": 0}
    if "rec18" not in want:      # the zero-skip mutants keep saying the record is intact
        want = {**want, "rec18": flags["v1"], "rec1c": flags["v2"], "rec20": flags["b3"] & 0xFF}
    return want


def mutated_check(machine, name, flags):
    """One bent-expectation run; returns a mismatch description or None."""
    rec, slots = scenario(machine)
    machine.w32(rec + 0x18, flags["v1"])
    machine.w32(rec + 0x1C, flags["v2"])
    machine.mu.mem_write(rec + 0x20, bytes((flags["b3"] & 0xFF,)))

    machine.call(ADDR, slots[1], slots[2], ecx=rec, edx=slots[0])
    got = read_cell(machine, slots, rec)
    want = mutated_expect(name, flags)
    diffs = [f"{k} {got[k]:#x}, bent model says {want[k]:#x}" for k in want if got[k] != want[k]]
    return None if not diffs else "; ".join(diffs)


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