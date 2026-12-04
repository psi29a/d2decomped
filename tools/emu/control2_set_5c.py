# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00500810 (control2_set_5c) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python control2_set_5c.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00500810

FUN_00500810 is a stdcall `ret 8` field setter on a struct pointer p
([EBP+8]): it requires the dword at [p] to be exactly 2, then stores its
second stack argument ([ebp+0xc], an untouched dword) at [p+0x5c] and returns
1. Any other value of that dword takes an assert failure in the source file
DAT_0x6cc837 at line 0x183 followed by the fatal exit FUN_00681e09(-1); nothing
is written on that path and the second argument is not read there. Callers:
FUN_004325b0 (the new-account notice, frontend-mainmenus.md) at 0x4325c5 and
0x4325d7, and FUN_00430390 at 0x4303a2 and 0x4303b4 — four call sites, each
passing the constant 0 as the stored value (XrefsTo + byte scan, measured
2026-12-04). It is the control2 counterpart of control6_set_5c (FUN_00500b20),
which asserts type 6 and stores EDX instead.

The oracle builds a guard band plus a sentinel-filled struct block with one
case value of [p] and one stored dword, calls the function once per case and
requires: on a passing value the return is 1, EIP halted at RET_MAGIC, [p+0x5c]
became exactly that stored dword and every other byte of the block (and both
guard bands) is unchanged; on a failing value the fatal path runs with error
number 0x183 and no byte changes at all. The expected outcome comes only from
the case's inputs, never from anything read back after the call.
`--mutation-check` plants one defect at a time in the model and requires each
to be caught on some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x500810
TYPE_OFF = 0           # required dword at [p]
SET_OFF = 0x5C         # destination field, receives the second stack argument
SIZE = 0x80            # struct block allocated by the oracle (covers +0x5c with slack)
GUARD = 128            # guard band on each side of the block
ERROR_LINE = 0x183     # assert line pushed before the fatal exit


class Fatal(Exception):
    """game.exe's fatal exit, carrying the recorded error number."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


def model(type_value, stored, mutation):
    """The expected outcome for [p] == type_value and second argument `stored`,
    computed only from the inputs.

    Returns ("ok", eax, (offset, value)) expecting +0x5c to hold `stored`
    after the call and nothing else changed, or ("fatal", None) meaning the
    assert path with no write at all. Mutations describe planted defects in
    this expectation.
    """
    if type_value != 2 and mutation != "guard_inverted":       # wrong requirement
        return ("fatal", None)
    if mutation == "not_stored":                                # bug: never stores the dword
        return ("ok", 1, None)
    value = stored + 1 if mutation == "stored_plus_one" else stored   # bug: adds 1
    offset = SET_OFF - 0x20 if mutation == "offset_wrong" else SET_OFF  # bug: +0x3c
    eax = 1 if mutation != "return_wrong" else 0                # bug: returns 0
    return ("ok", eax, (offset, value))


MUTATIONS = (
    "guard_inverted",   # any type value passes instead of exactly 2
    "stored_plus_one",  # stores the second argument + 1 instead of it
    "offset_wrong",     # stores at +0x3c instead of +0x5c
    "not_stored",       # leaves +0x5c untouched on the passing path
    "return_wrong",     # returns 0 instead of 1
)


def fixed_cases():
    """(type value, stored dword): both sides of the guard plus extremes of
    the stored value; the constant 0 the callers pass is included."""
    return [(0, 0), (1, 0xAAAA1234), (2, 0), (2, 1), (2, 0xFFFFFFFF), (2, 0x7FFFFFFF),
            (3, 0xDEADBEEF), (4, 0x12345678)]


def random_cases(rng, n):
    """Random stored dwords. Four in five cases carry the passing type 2, so the
    store path sees varied values; the rest draw a random type, which almost always
    fails the guard and covers the fatal path."""
    return [(2 if rng.random() < 0.8 else rng.getrandbits(32), rng.getrandbits(32))
            for _ in range(n)]


def build_block(type_value):
    """The deterministic sentinel-filled struct bytes with the case's [p] written in."""
    block = bytearray(SIZE)
    for i in range(SIZE):                   # non-zero sentinels so writes are visible
        block[i] = (i * 31 + type_value) % 251 or 0x5B
    block[TYPE_OFF: TYPE_OFF + 4] = (type_value & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(block)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    minimum = len(fixed_cases()) + 1        # every accepted --count adds >= 1 random case
    if args.count < minimum:
        raise SystemExit(f"--count must be at least {minimum} (fixed cases plus one random case)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    errors = []                             # assert lines recorded on the fatal path

    def note_error(current):                # FUN_00408090: record the assert line, no return value needed
        errors.append(current.arg(0))
        return 0

    machine.hook(0x408090, note_error, 0)
    machine.hook(0x408A60, lambda current: 0, 0)

    def fatal_exit(current):                # FUN_00681e09: the fatal exit never returns here
        raise Fatal(errors[-1] if errors else -1)

    machine.hook(0x681E09, fatal_exit, 0)

    low = bytes([(i * 13 + 7) % 256 for i in range(GUARD)])
    high = bytes([(i * 29 + 101) % 256 for i in range(GUARD)])
    cases = list(fixed_cases()) + random_cases(rng, args.count - len(fixed_cases()))

    def run_case(type_value, stored):
        """Call once against the real code; return ((kind, value, region), whole)."""
        block = build_block(type_value)
        whole = low + block + high
        mem = machine.alloc(GUARD + SIZE + GUARD)
        machine.mu.mem_write(mem, whole)
        struct = mem + GUARD
        try:
            eax = machine.call(ADDR, struct, stored & 0xFFFFFFFF, limit=10_000)
            eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        except Fatal as err:
            region = machine.read(mem, GUARD + SIZE + GUARD)
            return ("fatal", err.value, region), whole
        if eip_after != emu.RET_MAGIC:      # the stdcall ret 8 unwound to a real return
            raise SystemExit(f"type={type_value:#x}: did not return (EIP {eip_after:#x})")
        region = machine.read(mem, GUARD + SIZE + GUARD)
        return ("ok", eax, region), whole

    def compare(number, case, got, want):
        """got is run_case's result; want is the model outcome. Raises on mismatch."""
        kind, value_or_error, region = got
        type_value, stored = case
        if want[0] == "fatal":              # the assert path: no return and no write at all
            if kind != "fatal":
                raise SystemExit(f"case {number} type={type_value:#x}: returned where the code asserts")
            if value_or_error != ERROR_LINE:
                raise SystemExit(f"case {number} type={type_value:#x}: fatal with error {value_or_error:#x}, expected {ERROR_LINE:#x}")
            untouched = low + build_block(type_value) + high
            if region != untouched:
                idx = next(k for k in range(len(region)) if region[k] != untouched[k])
                raise SystemExit(f"case {number} type={type_value:#x}: fatal path wrote byte at offset {idx:#x}")
            return None
        if kind != "ok":
            raise SystemExit(f"case {number} type={type_value:#x}: assert where the code succeeds")
        want_eax, target = want[1], want[2]
        final = bytearray(build_block(type_value))   # never seed from the read-back region
        if target is not None:          # MOV dword ptr [p+off], second stack argument
            offset, value = target
            final[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
        expected_region = low + bytes(final) + high
        if region != expected_region:
            idx = next(k for k in range(len(region)) if region[k] != expected_region[k])
            where = f"guard-low byte {-GUARD - idx:#x}" if idx < GUARD else (
                f"+{idx - GUARD:#x} of the block" if idx < GUARD + SIZE else f"guard-high byte +{SIZE + idx - GUARD:#x}")
            raise SystemExit(f"case {number} type={type_value:#x}: memory differs at {where}: got={region[idx]:#02x} want={expected_region[idx]:#02x}")
        if value_or_error != want_eax:
            raise SystemExit(f"case {number} type={type_value:#x}: return {value_or_error}, want {want_eax}")

    def check_all(mutation):
        first_bad = None
        for number, case in enumerate(cases):
            got, whole = run_case(*case)
            want = model(case[0], case[1], mutation)
            try:
                compare(number, case, got, (want[0],) + tuple(want[1:]))
            except SystemExit as err:
                if mutation is None:
                    raise
                first_bad = (number, str(err))
                break
        return first_bad

    for number, case in enumerate(cases):
        got, whole = run_case(*case)
        want = model(case[0], case[1], None)
        compare(number, case, got, (want[0],) + tuple(want[1:]))
    print(f"ok: {len(cases)} cases of FUN_00500810 (control2_set_5c)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            first_bad = check_all(mutation)
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: case {first_bad[0]}: {first_bad[1]}")


if __name__ == "__main__":
    main()