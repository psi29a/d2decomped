# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fd170 (control_set_state5) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python control_set_state5.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fd170

FUN_004fd170 is a stdcall `ret 8` state setter on a struct pointer p
([EBP+8]): it requires the dword at [p] to be exactly 2, then stores the dword 5 at [p+0x44] and returns 1. Any other value of that dword takes an assert failure
in the source file DAT_0x6cc837 at line 0x9d followed by the fatal exit
FUN_00681e09(-1); nothing is written on that path. The second stack argument
(the constant 3 at the single call site) is never read. Only caller:
FUN_0042f890 at 0x42f8b9, measured 2026-12-04.

The oracle builds a guard band plus a sentinel-filled struct block with one
case value of [p], calls the function once per case and requires: on a passing
value the return is 1, EIP halted at RET_MAGIC, [p+0x44] became exactly 5 and
every other byte of the block (and both guard bands) is unchanged; on a
failing value the fatal path runs with error number 0x9d and no byte changes
at all. The expected outcome comes only from the case's [p] value, never from
anything read back after the call. `--mutation-check` plants one defect at a
time in the model and requires each to be caught on some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FD170
STATE_OFF = 0          # required dword at [p]
SET_OFF = 0x44         # destination field, receives 5
SIZE = 0x60            # struct block allocated by the oracle (covers +0x44 with slack)
GUARD = 128            # guard band on each side of the block
ERROR_LINE = 0x9D      # assert line pushed before the fatal exit


class Fatal(Exception):
    """game.exe's fatal exit, carrying the recorded error number."""

    def __init__(self, value):
        super().__init__(value)
        self.value = value


def model(state_value, mutation):
    """The expected outcome for [p] == state_value, computed only from the input.

    Returns ("ok", eax) with the expectation that +0x44 holds 5 after the call
    and nothing else changed, or ("fatal", None) meaning the assert path with no
    write at all. Mutations describe planted defects in this expectation.
    """
    if state_value != 2 and mutation != "guard_inverted":       # wrong requirement
        return ("fatal", None)
    if mutation == "not_stored":                                # bug: never stores the dword
        return ("ok", 1, None)
    value = 6 if mutation == "value_wrong" else 5               # bug: wrong stored value
    offset = SET_OFF - 4 if mutation == "offset_wrong" else SET_OFF   # bug: +0x40 instead of +0x44
    eax = 1 if mutation != "return_wrong" else 0                # bug: returns 0
    return ("ok", eax, (offset, value))


MUTATIONS = (
    "guard_inverted",   # any state value passes instead of exactly 2
    "value_wrong",      # stores 6 at +0x44 instead of 5
    "offset_wrong",     # stores at +0x40 instead of +0x44
    "not_stored",       # leaves +0x44 untouched on the passing path
    "return_wrong",     # returns 0 instead of 1
)


def fixed_states():
    """Values around and away from the guard: both sides of the comparison."""
    return (0, 1, 2, 3, 4, 5, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF)


def random_states(rng, n):
    return [rng.getrandbits(32) for _ in range(n)]


def build_block(state_value):
    """The deterministic sentinel-filled struct bytes with the case's [p] written in."""
    block = bytearray(SIZE)
    for i in range(SIZE):                   # non-zero sentinels so writes are visible
        block[i] = (i * 31 + state_value) % 251 or 0x5B
    block[STATE_OFF: STATE_OFF + 4] = (state_value & 0xFFFFFFFF).to_bytes(4, "little")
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
    minimum = len(fixed_states()) + 1       # every accepted --count adds >= 1 random case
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
    cases = list(fixed_states()) + random_states(rng, args.count - len(fixed_states()))

    def run_case(state_value):
        """Call once against the real code; return ("ok", eax, region) or ("fatal", error)."""
        block = build_block(state_value)
        whole = low + block + high
        mem = machine.alloc(GUARD + SIZE + GUARD)
        machine.mu.mem_write(mem, whole)
        struct = mem + GUARD
        try:
            eax = machine.call(ADDR, struct, limit=10_000)
            eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        except Fatal as err:
            region = machine.read(mem, GUARD + SIZE + GUARD)
            return ("fatal", err.value, region), whole
        if eip_after != emu.RET_MAGIC:      # the stdcall ret 8 unwound to a real return
            raise SystemExit(f"state={state_value:#x}: did not return (EIP {eip_after:#x})")
        region = machine.read(mem, GUARD + SIZE + GUARD)
        return ("ok", eax, region), whole

    def compare(number, state_value, got, want):
        """got is run_case's result; want is the model outcome. Raises on mismatch."""
        kind, eax_or_error, region = got
        if want[0] == "fatal":              # the assert path: no return and no write at all
            if kind != "fatal":
                raise SystemExit(f"case {number} state={state_value:#x}: returned where the code asserts")
            if eax_or_error != ERROR_LINE:
                raise SystemExit(f"case {number} state={state_value:#x}: fatal with error {eax_or_error:#x}, expected {ERROR_LINE:#x}")
            if region != low + build_block(state_value) + high:
                idx = next(k for k in range(len(region)) if region[k] != (low + build_block(state_value) + high)[k])
                raise SystemExit(f"case {number} state={state_value:#x}: fatal path wrote byte at offset {idx:#x}")
            return None
        if kind != "ok":
            raise SystemExit(f"case {number} state={state_value:#x}: assert where the code succeeds")
        want_eax, stored = want[1], want[2]
        final = bytearray(build_block(state_value))   # never seed from the read-back region
        if stored is not None:              # MOV dword ptr [p+off], value
            offset, value = stored
            final[offset:offset + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
        expected_region = low + bytes(final) + high
        if region != expected_region:
            idx = next(k for k in range(len(region)) if region[k] != expected_region[k])
            where = f"guard-low byte {-GUARD - idx:#x}" if idx < GUARD else (
                f"+{idx - GUARD:#x} of the block" if idx < GUARD + SIZE else f"guard-high byte +{SIZE + idx - GUARD:#x}")
            raise SystemExit(f"case {number} state={state_value:#x}: memory differs at {where}: got={region[idx]:#02x} want={expected_region[idx]:#02x}")
        if eax_or_error != want_eax:
            raise SystemExit(f"case {number} state={state_value:#x}: return {eax_or_error}, want {want_eax}")

    def check_all(mutation):
        first_bad = None
        for number, state_value in enumerate(cases):
            got, whole = run_case(state_value)
            want = model(state_value, mutation)
            try:
                compare(number, state_value, got, (want[0],) + tuple(want[1:]))
            except SystemExit as err:
                if mutation is None:
                    raise
                first_bad = (number, state_value, str(err))
                break
        return first_bad

    for number, state_value in enumerate(cases):
        got, whole = run_case(state_value)
        want = model(state_value, None)
        compare(number, state_value, got, (want[0],) + tuple(want[1:]))
    print(f"ok: {len(cases)} cases of FUN_004fd170 (control_set_state5)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            first_bad = check_all(mutation)
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {first_bad[2]}")


if __name__ == "__main__":
    main()