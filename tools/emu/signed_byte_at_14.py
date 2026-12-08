# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00643890 (signed_byte_at_14) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python signed_byte_at_14.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00643890

FUN_00643890 is a leaf (XrefsTo found nothing, measured 2026-12-05). It takes
one stack pointer (ret 4): when that pointer is null, or the pointer it holds
is null, it returns 0; otherwise it returns the byte at (**p + 0x14) sign
extended through a dword (MOVSX). The two null guards are the only branches.
The oracle sweeps all 256 byte values through the real function, fills the
rest of each record with distinct bytes so a wrong-offset read cannot hide,
and checks that nothing around the record is written.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x643890

MASK32 = 0xFFFFFFFF
RECORD_SIZE = 0x20


class CaseFailure(Exception):
    pass


def extend_byte(value):
    """What MOVSX of a byte produces: sign through the high bit."""
    b = value & 0xFF
    return (b - 0x100 if b >= 0x80 else b) & MASK32


def scenario_record(machine, rng=None, fill=None):
    """A pointer-to-pointer whose slot holds a record base; returns both."""
    p = machine.alloc(4)
    base = machine.alloc(RECORD_SIZE)
    if fill is None:
        fill = bytes(rng.randrange(1, 256) for _ in range(RECORD_SIZE)) if rng else bytes(RECORD_SIZE)
    machine.mu.mem_write(base, fill)
    machine.w32(p, base)
    return p, base


def check_null_guard(machine, p):
    got = machine.call(ADDR, p) & MASK32
    if got != 0:
        raise CaseFailure(f"null path returned {got:#x}, model says 0")


def check_record_case(machine, value, rng=None):
    """One record whose +0x14 byte is `value`; neighbors filled distinctly."""
    fill = bytearray(rng.randrange(1, 256) for _ in range(RECORD_SIZE)) if rng else bytearray(RECORD_SIZE)
    fill[0x14] = value & 0xFF
    p, base = scenario_record(machine, fill=bytes(fill))
    guard_before = bytes(machine.read(base - 4, RECORD_SIZE + 8))
    want = extend_byte(value)                       # before the call, from inputs only
    got = machine.call(ADDR, p) & MASK32
    if got != want:
        raise CaseFailure(f"byte {value:#02x}: returned {got:#x}, model says {want:#x}")
    guard_after = bytes(machine.read(base - 4, RECORD_SIZE + 8))
    if guard_after != guard_before:
        raise CaseFailure(f"byte {value:#02x}: memory around the record was modified")


def mutated_check(machine, name, value):
    """One bent-expectation run against the real function; mismatch or None."""
    fill = bytearray(bytes((value ^ 0x5A) & 0xFF for _ in range(RECORD_SIZE)))
    fill[0x14] = value & 0xFF
    if name == "offset_bent_to_15":                 # make +0x15 disagree with the bent read
        fill[0x15] = ((value ^ 0xA5) & 0xFF)
    p, base = scenario_record(machine, fill=bytes(fill))
    got = machine.call(ADDR, p) & MASK32

    if name == "zero_extend_byte":
        want = value & 0xFF                         # no MOVSX sign extension
    elif name == "offset_bent_to_15":
        want = extend_byte((value ^ 0xA5) & 0xFF)   # the +0x15 byte instead of +0x14
    else:
        raise ValueError(name)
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

    # Guard sides first: a null outer pointer and a slot holding null.
    check_null_guard(machine, 0)
    null_slot = machine.alloc(4)
    machine.w32(null_slot, 0)
    check_null_guard(machine, null_slot)
    print("null guards ok")

    # Small domain: enumerate all 256 byte values at +0x14.
    for value in range(256):
        check_record_case(machine, value)
    print("256 byte values ok")

    # Fixed random-filled records beyond the sweep up to --count.
    cases = list(range(256))
    while len(cases) < args.count:
        extra = rng.randrange(256)
        p, base = scenario_record(machine, rng=rng)
        fill = bytearray(bytes(machine.read(base, RECORD_SIZE)))
        fill[0x14] = extra & 0xFF
        machine.mu.mem_write(base, bytes(fill))
        want = extend_byte(extra)
        got = machine.call(ADDR, p) & MASK32
        if got != want:
            raise SystemExit(f"case {len(cases)}: byte {extra:#02x}: returned {got:#x}, model says {want:#x}")
        cases.append(extra)                       # the loop bound tracks completed cases
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name in ("zero_extend_byte", "offset_bent_to_15"):
        caught_at = None
        for value in range(256):
            if mutated_check(machine, name, value) is not None:
                caught_at = value
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught at byte {caught_at:#02x}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()