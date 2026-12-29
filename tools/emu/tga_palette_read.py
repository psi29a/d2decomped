# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's TGA colour-map read, FUN_006c5150.

Run: cd tools/emu; .venv/bin/python -u tga_palette_read.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 006c5150

Read from the disassembly (0x6c5150..0x6c5210, RET 8) and from storm-bmp.md
("TGA, FUN_006c54d0", which reads a map and converts it with this function):
EAX the colour-map bytes, ECX the TGA directory whose word at +3 is the first
index, whose word at +5 is the entry count and whose byte at +7 is the entry's
bit count; two stack words, the expected byte count (+8) and the destination
palette (+0xc). The entries are (bits + 7) >> 3 bytes a step -- the CDQ/AND at
0x6c5160..0x6c5167 leaves that addend zero for a byte's worth of bits, and the
SAR at 0x6c5178 is the division. A count times that step which reads unequal to
the size argument answers 0 with the palette untouched (0x6c5181..0x6c5191), so
the caller's own arithmetic has to agree with the map. On a match,
FUN_0041d300 -- memset through 0x681ef0 -- zeroes the entries below the first
index (first * 4 bytes at 0x6c5194..0x6c519d), then, when `first` reads below
above `first`, that is unless the count reads 0, stores each entry from the map
as src[2], src[1], src[0] and a fourth byte that is src[3] only while the step
is above 3 (0x6c51af..0x6c51d8): the swap collision.md's B G R note describes,
and the alpha a 24-bit map has not got. The last memset zeroes from entry
`first + count`, or from `first` when that copy was skipped, up to 256 (the
size is (0x100 - start) * 4 at 0x6c51e5..0x6c51f5), and the function answers
1. EBX, ESI, EDI and EBP come back as they went in. Two call sites:
FUN_006c54d0 at 0x6c566b and FUN_006c5730 at 0x6c57e7 (XrefsTo, measured
today).

Twelve planted defects are caught by --mutation-check: the_size_check_is_dropped,
the_head_is_not_zeroed, the_entry_start_ignores_the_first_index,
the_channel_order_keeps_the_source, the_alpha_comes_from_the_first_byte,
the_alpha_test_is_always_taken, the_alpha_is_never_taken,
the_copy_guard_reads_the_count, the_tail_starts_where_the_head_stopped,
the_tail_is_not_zeroed, the_source_walks_four_bytes_a_step and
eax_answers_the_other_way. The whole palette block is read back after each run,
guard words included, so a memset that overruns shows.

Re-check with "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript
Disasm 0x6c5150 0x6c5210 and XrefsTo 0x6c5150.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

FUNC = 0x6C5150
NAME = "tga_palette_read"
FIRST_WORD = 0x3                                # the directory's first index
COUNT_WORD = 0x5                                # its entry count
BITS_BYTE = 0x7                                 # its entry bit count
DIR_BLOCK = 0x20                                # bytes the rig gives the directory
ENTRY_BYTES = 4                                 # what a palette entry holds
PALETTE_WORDS = 256                             # entries the function fills to
GUARD_WORDS = 24                                # words past the palette it must not touch
MAP_MAX = 1024                                  # bytes of colour map the rig maps
DEST_BLOCK = (PALETTE_WORDS + GUARD_WORDS) * ENTRY_BYTES
FILL = 0x5A                                     # the byte pattern the rig writes
CALL_LIMIT = 200000                             # two memsets and a short loop
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000  # where RET 8 leaves the stack
ENTRY_EBX = 0x11223344                          # registers the run must restore
ENTRY_ESI = 0x55667788
ENTRY_EDI = 0x99AABBCC
ENTRY_EBP = 0x00BEB00B

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "the_size_check_is_dropped",
    "the_head_is_not_zeroed",
    "the_entry_start_ignores_the_first_index",
    "the_channel_order_keeps_the_source",
    "the_alpha_comes_from_the_first_byte",
    "the_alpha_test_is_always_taken",
    "the_alpha_is_never_taken",
    "the_copy_guard_reads_the_count",
    "the_tail_starts_where_the_head_stopped",
    "the_tail_is_not_zeroed",
    "the_source_walks_four_bytes_a_step",
    "eax_answers_the_other_way",
)


class CaseFailure(Exception):
    pass


def s32(value):
    """A 32-bit value read as a signed integer, the way CMP/JGE read it."""
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class Case:
    """One call: a colour map, a TGA directory and a size the caller claims."""

    def __init__(self, machine, first=0, count=4, bits=24, size=None, map_bytes=None):
        self.first = first & 0xFFFF
        self.count = count & 0xFFFF
        self.bits = bits & 0xFF
        self.step = (self.bits + 7) >> 3         # the bytes each entry takes
        self.map_bytes = (map_bytes if map_bytes is not None
                          else self.count * self.step)
        self.size = self.map_bytes if size is None else size
        self.dir_block = machine.alloc(DIR_BLOCK)
        self.map = machine.alloc(MAP_MAX)
        self.dest = machine.alloc(DEST_BLOCK)
        self.fill_map = bytes((index * 37 + 11) & 0xFF for index in range(MAP_MAX))

    def arm(self, machine):
        """Write the directory, the colour map and the patterned palette."""
        machine.mu.mem_write(self.dir_block, bytes(DIR_BLOCK))
        machine.mu.mem_write(self.dir_block + FIRST_WORD,
                             self.first.to_bytes(2, "little"))
        machine.mu.mem_write(self.dir_block + COUNT_WORD,
                             self.count.to_bytes(2, "little"))
        machine.mu.mem_write(self.dir_block + BITS_BYTE, bytes([self.bits]))
        machine.mu.mem_write(self.map, self.fill_map)
        machine.mu.mem_write(self.dest, bytes([FILL]) * DEST_BLOCK)

    def map_byte(self, index):
        """The colour-map byte at an index, or 0 past the rig's block."""
        if not 0 <= index < MAP_MAX:
            raise CaseFailure(f"map index {index} leaves the block")
        return self.fill_map[index]


def simulate(case, claim=None):
    """What one call leaves: the palette bytes written and the answer in EAX."""
    step = case.step
    total = (case.count * step) & 0xFFFFFFFF     # IMUL keeps the low word
    mismatch = total != (case.size & 0xFFFFFFFF)
    if claim == "the_size_check_is_dropped":
        mismatch = False

    writes = {}

    def put(address, value):
        writes[address] = value & 0xFF

    def zero(start_entry, entry_count):
        for index in range(entry_count * ENTRY_BYTES):
            put(case.dest + ENTRY_BYTES * start_entry + index, 0)

    if mismatch:
        want_eax = 1 if claim == "eax_answers_the_other_way" else 0
        return writes, want_eax

    first = case.first
    count = case.count
    if claim != "the_head_is_not_zeroed":
        zero(0, first)                           # the entries below the first index

    copies = s32(first) < s32(first + count)     # the guard compares with the last index,
    if claim == "the_copy_guard_reads_the_count":  # so only a zero count skips the copy
        copies = s32(first) < s32(count)
    for step_index in range(count if copies else 0):
        entry = first if claim != "the_entry_start_ignores_the_first_index" else 0
        source = step_index * (4 if claim == "the_source_walks_four_bytes_a_step" else step)
        base = case.dest + ENTRY_BYTES * (entry + step_index)
        if claim == "the_channel_order_keeps_the_source":
            order = (0, 1, 2)
        else:
            order = (2, 1, 0)
        for offset, source_offset in enumerate(order):
            put(base + offset, case.map_byte(source + source_offset))
        if claim == "the_alpha_comes_from_the_first_byte":
            alpha = case.map_byte(source)
        elif claim == "the_alpha_is_never_taken":
            alpha = 0
        elif step > 3 or claim == "the_alpha_test_is_always_taken":
            alpha = case.map_byte(source + 3)
        else:
            alpha = 0                            # a 24-bit map has no fourth byte
        put(base + 3, alpha)

    tail = (first + count) if copies else first
    if claim == "the_tail_starts_where_the_head_stopped":
        tail = first                             # the entries the map just filled again
    if claim != "the_tail_is_not_zeroed":
        zero(tail, PALETTE_WORDS - tail)         # up to entry 256

    want_eax = 0 if claim == "eax_answers_the_other_way" else 1
    return writes, want_eax


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent one when claimed."""
    case.arm(machine)
    writes, want_eax = simulate(case, claim)
    machine.call(FUNC, case.size & 0xFFFFFFFF, case.dest, ecx=case.dir_block,
                 limit=CALL_LIMIT,
                 regs={"eax": case.map, "ebx": ENTRY_EBX, "esi": ENTRY_ESI,
                       "edi": ENTRY_EDI, "ebp": ENTRY_EBP})
    mu = machine.mu
    diffs = []
    for index in range(DEST_BLOCK):
        want = writes.get(case.dest + index, FILL)
        got = mu.mem_read(case.dest + index, 1)[0]
        if got != want:
            diffs.append(f"palette byte {index} is {got:#x}, the model wants {want:#x}")
            break
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_eax:
        diffs.append(f"EAX is {got:#x}, the model wants {want_eax:#x}")
    for name, register, keep in (("EBX", UC_X86_REG_EBX, ENTRY_EBX),
                                 ("ESI", UC_X86_REG_ESI, ENTRY_ESI),
                                 ("EDI", UC_X86_REG_EDI, ENTRY_EDI)):
        got = mu.reg_read(register)
        if got != keep:
            diffs.append(f"{name} is {got:#x}, the model wants {keep:#x}")
    got = mu.reg_read(UC_X86_REG_EBP)
    if got != ENTRY_EBP:
        diffs.append(f"EBP is {got:#x}, the model wants {ENTRY_EBP:#x}")
    got = mu.reg_read(UC_X86_REG_ESP)
    if got != FINAL_ESP:
        diffs.append(f"ESP is {got:#x}, RET 8 leaves it at {FINAL_ESP:#x}")
    got = mu.reg_read(UC_X86_REG_EIP)
    if got != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {got:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs[:6]))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                   # first 0, 24-bit
        Case(machine, bits=32, first=1, count=2),                         # an alpha and a head
        Case(machine, size=95, bits=24),                                  # a size off by one
        Case(machine, bits=8, count=6),                                   # one byte an entry
        Case(machine, bits=16, first=2, count=3),                         # two bytes an entry
        Case(machine, bits=15, first=0, count=4),                         # the rounding up
        Case(machine, first=5, count=0),                                  # an empty map past 0
        Case(machine, bits=32, first=0, count=256),                       # a whole palette
        Case(machine, first=250, count=6),                                # a map past 256
        Case(machine, bits=9, first=1, count=3),                          # nine bits an entry
    ]


def random_cases(rng, machine, count):
    """Calls with other indices, counts, bit widths and sizes."""
    cases = []
    for _ in range(count):
        bits = rng.choice([8, 15, 16, 24, 32, rng.randrange(1, 33)])
        first = rng.choice([0, rng.randrange(0, 8), rng.randrange(0, 257)])
        room = max(0, min(256 - first, (MAP_MAX // ((bits + 7) >> 3)) - 1))
        count_entries = rng.randrange(0, room + 1) if first <= 256 else rng.randrange(0, 9)
        size = count_entries * ((bits + 7) >> 3)
        if rng.randrange(8) == 0:
            size += rng.choice([-1, 1])
        cases.append(Case(machine, first=first, count=count_entries, bits=bits, size=size))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"first {case.first}, count {case.count}, bits {case.bits}, "
            f"size argument {case.size} for {case.map_bytes} map bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--count", type=int, default=40)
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
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()