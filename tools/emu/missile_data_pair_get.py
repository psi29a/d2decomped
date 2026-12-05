# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064a7f0 (missile_data_pair_get) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_data_pair_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064a7f0

FUN_0064a7f0 is a leaf (XrefsTo found nothing, measured 2026-12-05) and the
read-side mirror of FUN_0064a7b0 (missile_set_data_20_pair), which stores into
the very slots this function reads. Three stack pointers (ret 0xc): a record
and two outputs. When the record is null, its first dword differs from 3, or
its data pointer at +0x14 is null, both outputs get the default pair (0, -1);
otherwise they receive the dwords at data +0x20 and +0x24. The oracle covers
each guard side with canary-filled outputs, compares against values built from
the inputs before the call, and checks that the data block is left untouched.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64A7F0

MASK32 = 0xFFFFFFFF
DATA_FILL = 0xC7C7C7C7         # data block: an untouched slot stays recognisable


class CaseFailure(Exception):
    pass


def build(machine, type_value=3, data_ok=True, pair=(0x11111111, 0x22222222)):
    """Record plus a canary-filled data block carrying the given pair."""
    rec = machine.alloc(0x20)
    machine.mu.mem_write(rec, bytes(0x20))
    data_base = None
    if data_ok:
        data_base = machine.alloc(0x30)
        machine.mu.mem_write(data_base, bytes((DATA_FILL & 0xFF,) * (4 * 12)))
        machine.w32(data_base + 0x20, pair[0])
        machine.w32(data_base + 0x24, pair[1])
    machine.w32(rec, type_value & MASK32)
    machine.w32(rec + 0x14, data_base or 0)
    return rec, data_base


def check_case(machine, rec, data_base, want2, want3):
    """Call with canary-filled outputs; compare both slots and the data block."""
    o2 = machine.alloc(4)
    o3 = machine.alloc(4)
    machine.w32(o2, 0xDEADBEEF)
    machine.w32(o3, 0xFEEDFACE)
    body_before = bytes(machine.read(data_base, 0x30)) if data_base else b""
    machine.call(ADDR, rec, o2, o3)

    diffs = []
    got2 = machine.r32(o2) & MASK32
    got3 = machine.r32(o3) & MASK32
    if got2 != want2:
        diffs.append(f"*out2 {got2:#x}, model says {want2:#x}")
    if got3 != want3:
        diffs.append(f"*out3 {got3:#x}, model says {want3:#x}")
    if data_base and bytes(machine.read(data_base, 0x30)) != body_before:
        diffs.append("the data block was modified")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def mutant_defaults_swapped(machine):
    """Bent model: a guard failure yields -1 then 0 instead of 0 then -1."""
    rec, data_base = build(machine)                     # any path; use the default branch
    o2 = machine.alloc(4)
    o3 = machine.alloc(4)
    machine.call(ADDR, 0, o2, o3)                       # null record -> defaults
    got2 = machine.r32(o2) & MASK32
    got3 = machine.r32(o3) & MASK32
    if (got2, got3) == (0xFFFFFFFF & MASK32, 0):        # what the bend expects
        return None
    return f"bent model gives (-1, 0), real gives ({got2:#x}, {got3:#x})"


def mutant_type_guard_ignored(machine):
    """Bent model: a wrong type marker still reads the data pair."""
    rec, data_base = build(machine, type_value=7, pair=(0x42424242, 0x56565656))
    o2 = machine.alloc(4)
    o3 = machine.alloc(4)
    machine.call(ADDR, rec, o2, o3)
    got2 = machine.r32(o2) & MASK32
    if got2 == (0x42424242 & MASK32):                   # what the bend expects
        return None
    return f"bent model reads 0x42424242, real left {got2:#x}"


def mutant_second_slot_from_plus_28(machine):
    """Bent model: *out3 comes from data +0x28 instead of +0x24."""
    rec, data_base = build(machine, pair=(0x11111111, 0x22222222))
    machine.w32(data_base + 0x28, 0x33333333)           # a third distinct value
    o2 = machine.alloc(4)
    o3 = machine.alloc(4)
    machine.call(ADDR, rec, o2, o3)
    got3 = machine.r32(o3) & MASK32
    if got3 == (0x33333333 & MASK32):                   # what the bend expects
        return None
    return f"bent model reads +0x28 ({got3:#x} is +0x24), real gave {got3:#x}"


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
    default_pair = (0, 0xFFFFFFFF)

    # Guard sides: each must produce the default pair even with a live data block.
    rec, data_base = build(machine)                     # full path first
    check_case(machine, rec, data_base, 0x11111111, 0x22222222)
    check_case(machine, 0, None, *default_pair)         # null record
    rec5, data5 = build(machine, type_value=5)          # wrong type marker
    check_case(machine, rec5, data5, *default_pair)
    rec_n, _ = build(machine, data_ok=False)            # null data pointer
    check_case(machine, rec_n, None, *default_pair)
    print("guards ok")

    cases = [(0x11111111, 0x22222222)]                  # deterministic full-path pair
    while len(cases) < args.count:
        pair = (rng.randrange(-(1 << 31), 1 << 31) & MASK32,
                rng.randrange(-(1 << 31), 1 << 31) & MASK32)
        rec_r, data_r = build(machine, pair=pair)
        check_case(machine, rec_r, data_r, pair[0], pair[1])
        cases.append(pair)
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    mutants = (("defaults_swapped", mutant_defaults_swapped),
               ("type_guard_ignored", mutant_type_guard_ignored),
               ("second_slot_from_plus_28", mutant_second_slot_from_plus_28))
    uncaught = []
    for name, run in mutants:
        mismatch = run(machine)
        if mismatch is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught — {mismatch}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()