# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c99f6 (table_shift_xor_hash) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python table_shift_xor_hash.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c99f6

FUN_006c99f6 is a fastcall hash of a byte string (measured 2026-12-05; XrefsTo found
one caller, FUN_00531e30, which net-join.md documents as the checksum stored at client
+0x18c when a save chunk fills). ECX holds the data and EDX the byte count. A zero
count raises the diagnostic/exit idiom: assert_caller_address(0x40), FUN_00408a60 on
the empty string at DAT_006cc837, then FUN_00681e09(-1). For count >= 1 it seeds
h = -1 and for each byte does h = (h >> 8) ^ T[data[i] ^ (h & 0xff)] with a 256-entry
dword table at DAT_006fd3e8, returning ~h. The oracle sweeps all 256 single-byte inputs
and walks random strings against a model built from the disassembly alone.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C99F6
TABLE = 0x6FD3E8                             # the 256-entry dword hash table DAT_006fd3e8
DIAG_STR = 0x6CC837                          # the empty string handed to FUN_00408a60 on the abort path

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


class GuardFired(Exception):
    """Raised from the FUN_00408a60 hook: the zero-count diagnostic fired."""


def model(data, table, bug=None):
    """(~h) the walk produces; ``bug`` bends one decision for the mutants."""
    h = 0xFFFFFFFF
    for b in data:
        if bug == "index_ignores_h":
            idx = b & 0xFF
        else:
            idx = (b ^ (h & 0xFF)) & 0xFF
        shift = 7 if bug == "shift_by_seven" else 8
        h = ((h >> shift) ^ table[idx]) & MASK32
    return h if bug == "final_complement_dropped" else (~h) & MASK32


def read_table(machine):
    return [machine.r32(TABLE + 4 * i) for i in range(256)]


def hash_bytes(machine, data):
    """The real function's result for ``data`` (count = len(data), must be >= 1)."""
    ptr = machine.alloc(len(data) + 8)
    machine.mu.mem_write(ptr, bytes(data))
    got = machine.call(ADDR, ecx=ptr & MASK32, edx=len(data) & MASK32) & MASK32
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"data {bytes(data[:16]).hex()}: call did not return")
    return got


def arm_guard(machine):
    """Replace the diagnostic callees so an abort path raises instead of exiting."""
    seen = []

    def assert_caller(e):
        seen.append(("assert", e.arg(0)))
        return 0

    def diag(e):
        seen.append(("diag", e.arg(0)))
        raise GuardFired()

    machine.hook(0x408090, assert_caller, 0)   # assert_caller_address: returns a value, pops nothing
    machine.hook(0x408A60, diag, 0)            # the printer; its ADD ESP cleanup is never reached
    return seen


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
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    table = read_table(machine)
    seen = arm_guard(machine)

    for b in range(256):                                            # every single-byte input, both ends included
        want = model([b], table)
        got = hash_bytes(machine, [b])
        if got != (want & MASK32):
            raise CaseFailure(f"single byte {b:#04x}: real {got:#x} != model {want:#x}")

    cycle = bytes(range(256))                                       # one full walk over every table slot
    want = model(cycle, table)
    got = hash_bytes(machine, cycle)
    if got != (want & MASK32):
        raise CaseFailure(f"256-byte cycle: real {got:#x} != model {want:#x}")

    rng = random.Random(args.seed)                                  # random walks of many lengths and byte mixes
    for _ in range(args.count):
        length = rng.randrange(1, 40)
        if rng.randrange(4) == 0:
            data = bytes([rng.randrange(256)]) * length             # runs of one value
        else:
            data = bytes(rng.randrange(256) for _ in range(length))
        want = model(data, table)
        got = hash_bytes(machine, data)
        if got != (want & MASK32):
            raise CaseFailure(f"data {data.hex()[:48]}: real {got:#x} != model {want:#x}")

    try:                                                            # the zero-count diagnostic path
        hash_bytes(machine, b"")
    except GuardFired:
        pass
    else:
        raise CaseFailure("zero count did not reach the diagnostic/exit path")
    if seen[0] != ("assert", 0x40) or seen[1] != ("diag", DIAG_STR):
        raise CaseFailure(f"guard report wrong: {seen}")

    print("all scenarios ok")

    if args.mutation_check:
        cases = [                                                  # each mutant must diverge on its input
            ("index_ignores_h", bytes([0x00])),                     # the index would drop the h & 0xff part
            ("shift_by_seven", bytes([0xAA, 0x55])),                # the accumulator would shift by seven, not eight
            ("final_complement_dropped", bytes([0x41])),            # the final NOT would be missing
        ]
        for name, data in cases:
            real = hash_bytes(machine, data)
            bent = model(data, table, bug=name) & MASK32
            if real == bent:
                raise CaseFailure(f"mutant {name} was not caught on data {data.hex()}")
            print(f"mutant {name}: caught — data {data.hex()}: real {real:#x}, bent {bent:#x}")
        print("mutants ok")


if __name__ == "__main__":
    main()