# SPDX-License-Identifier: GPL-3.0-or-later
r"""sgamedata_table_empty against game.exe (FUN_00450520).

    cd tools/emu
    .venv/bin/python -u sgamedata_table_empty.py \
        --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00450520

FUN_00450520 (0x450520..0x450547, 40 bytes) is vtable slot 3 of the
SGAMEDATA hash table's vtable at 0x6d5e5c (net-join.md:592): empty the
table and keep its storage. The table arrives in ECX, plain RET:

    push 1                            ; the mode word sdata_table_clear wants
    ESI = the table
    FUN_0044FA00(ESI, 1)              ; sdata_table_clear; ret 4 pops the flag
    [table+0x10] = 0 and [table+0x24] = 0     (the count and the mask)
    ESI += 0x14
    FUN_0044FF60(ECX = ESI)           ; the bucket array is freed; plain RET
    [ESI], [ESI+4], [ESI+8] = 0       ; +0x14, +0x18, +0x1c zeroed

The observables are the call log - the table and mode handed to the clear,
and the sub-structure's address handed to the bucket free - and the table
block afterwards: only +0x10, +0x24 and +0x14..+0x1c may change.

Six mutants - the mode word zeroed, either counter zeroed one byte off,
the buckets freed at +0x18 instead of +0x14 and two of the three words
zeroed at a shifted offset - each diverges on a fixed case (the self-check
below proves it) and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu


GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x450520
NAME = "sgamedata_table_empty"
CLEAR_F = 0x44FA00                  # sdata_table_clear; ECX table, stack mode, ret 4
FREE_F = 0x44FF60                   # the bucket array free; ECX the sub-structure
TABLE_BYTES = 0x40                  # the block seeded as the table

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("clear_mode_zero", 0x450523, 0x01, 0x00),            # push 0 instead of 1
    ("count_one_byte_high", 0x45052F, 0x10, 0x11),        # zeroes +0x11
    ("mask_offset_shifted", 0x450532, 0x24, 0x28),        # zeroes +0x28
    ("free_gets_table_plus_18", 0x450535, 0x14, 0x18),   # add esi, 0x18
    ("word_one_offset_shifted", 0x450541, 0x04, 0x05),   # zeroes +0x19
    ("word_three_offset_shifted", 0x450544, 0x08, 0x09), # zeroes +0x1d
]


class CaseFailure(Exception):
    """A run disagrees with the model."""


class Rig:
    """One emulator; the clear and the bucket free are recorders."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.log = []
        machine.hook(CLEAR_F, self._clear, 1)
        machine.hook(FREE_F, self._free, 0)

    def _clear(self, machine):
        table = machine.mu.reg_read(UC_X86_REG_ECX)       # the table comes in ECX
        self.log.append(("clear", table, machine.arg(0)))
        return 0                                          # discarded by the caller

    def _free(self, machine):
        self.log.append(("free", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0


def verify(rig, case):
    """One real call against the model."""
    machine = rig.machine
    block = machine.alloc(TABLE_BYTES)
    machine.mu.mem_write(block, bytes((case["seed"] + i * 7) & 0xFF
                                      for i in range(TABLE_BYTES)))
    want = [("clear", block, 1), ("free", block + 0x14)]
    rig.log.clear()
    machine.call(FUNC, ecx=block)
    if rig.log != want:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want}")
    expect = bytearray((case["seed"] + i * 7) & 0xFF for i in range(TABLE_BYTES))
    for at, value in ((0x10, 0), (0x24, 0), (0x14, 0), (0x18, 0), (0x1c, 0)):
        expect[at:at + 4] = value.to_bytes(4, "little")
    got = bytes(machine.read(block, TABLE_BYTES))
    if got != bytes(expect):
        raise CaseFailure("the table changed beyond +0x10, +0x24 and +0x14..+0x1c")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        import pefile
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:02x} — the mutation table is stale")


# Two different seed bytes over the block - the pattern makes a shifted or
# missing zero visible wherever it lands (fixed cases first so `--count 1`
# reaches each catch).
FIXED = [
    ("seed_low", {"seed": 0x00}),
    ("seed_high", {"seed": 0xA5}),
]


def random_case(rng):
    """Any seed byte for the block's pattern."""
    return {"seed": rng.randrange(256)}


def probe(exe, address, broken, case):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults has diverged too."""
    mrig = Rig(exe)
    mrig.machine.mu.mem_write(address, bytes([broken]))
    try:
        verify(mrig, case)
        return False
    except (CaseFailure, RuntimeError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    rig = Rig(exe)

    for name, case in FIXED:
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        case = random_case(rng)
        try:
            verify(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = 0
                while not caught and index < 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()