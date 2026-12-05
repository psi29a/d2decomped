# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00475b80 and FUN_00475c40 on game.exe 1.14d, against a model written
from their disassembly.

Run: cd tools/emu && .venv/bin/python view_row_ramps.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00475b80 FUN_00475c40

The two row tables the view is built from, 0xc0 apart and sharing one callee.
Their caller 0x475df0 asks each for a block and keeps the pointers in
DAT_007b953c..DAT_007b9550, the slots `view_create` asserts.  Both take a row
count at `[EBP+0x8]` and a column count at `[EBP+0xc]`, clean them with
`RET 0x8`, allocate through 0x517993 -- the VirtualAlloc wrapper, which is
`PUSH 0x40` / `PUSH 0x3000` / `PUSH ECX` / `PUSH 0` / `CALL` / `RET` and so
pops nothing -- and fill the block from an accumulator that starts at
`row << 16`.  Both were disassembled on 2026-12-05 and run the same shape:

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x18 (0x1c in FUN_00475c40)
    PUSH EBX; PUSH ESI          ; the row test sits between these and PUSH EDI
                                ; in FUN_00475c40, whose epilogue for a zero
                                ; row count skips that POP as well
    row loop, row = 0..rows-1 ([EBP-0x8] counts up, JC while row < rows):
      the accumulator base = row << 16, kept in a slot and reloaded per block
      [EBP-0x4] = [EBP-0xc], the numerator base, which drops 0x10000 per row
      block loop, block = 0..rows-1 (a slot reloaded with the row count):
        EAX = the numerator; CDQ; IDIV the column count; the quotient kept
        TEST the column count; JBE past the block    ; the IDIV just above
          faults on a zero column count first, so that arm is out of reach
        the column count steps: the accumulator byte, then accumulator += quotient
        [EBP-0x4] += 0x10000, the numerator of the next block
      the numerator base drops 0x10000; row += 1; JC the row loop
    EAX = the pointer; POP EDI; POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0x8

The accumulator byte is `(accumulator + (accumulator < 0 ? 0xffff : 0)) >> 16`
taken as a byte, and the numerator of block b of row r is `(b - r) * 0x10000`,
divided by the column count truncated towards zero, once per block.

`FUN_00475b80` (0x475b80..0x475c21, 161 bytes) asks for
`rows * rows * columns + 3` bytes and stores one byte per step with
`MOV byte ptr [EDI],AL; ADD EDI,1`, so the block holds `rows * rows * columns`
bytes, the allocation less the 3.

`FUN_00475c40` (0x475c40..0x475d1b, 214 bytes) asks for
`rows * rows * (columns + 1) * 4` bytes and stores `0x7b5c10 + (byte << 8)` per
step with `MOV dword ptr [ESI],EDX; ADD ESI,4`; after the column count steps of
a block it stores one more dword holding the byte of that block's last step, so
the block holds `rows * rows * (columns + 1)` dwords, the allocation exactly.
Its `MOV CL,[EBP+0xf]` at 0x475c75 reads the high byte of the column count, and
the first step of the block overwrites CL before the dword after the block reads
it, so that read only matters on the arm the IDIV makes out of reach.

Watched memory is a 0x8000-byte arena the allocation hook answers from: the hook
returns one random 16-byte aligned address inside it per case, the arena keeps a
sentinel pattern everywhere else, and the bytes the table writes are read back
with it.  Below the frame a 0x20-byte window at `entry ESP - 0x60` keeps a
second sentinel, and the 12 bytes at the entry ESP (`RET_MAGIC`, the row count,
the column count) are read back as well.  The registers kept are `EBX`, `ESI`,
`EDI` and `EBP`, which the three `POP`s and `MOV ESP,EBP` restore: they are
entered with random values and read back.  `EAX` leaves as the allocated
pointer and `ESP` as the entry ESP, which the `RET 0x8` leaves after popping the
return address and the two arguments.  One callee is hooked: 0x517993, with the
0 stack words it pops, recording the size in `ECX` and answering one random
address.  A case whose column count is 0 stops at the `IDIV` instead of returning
to `RET_MAGIC`, and the EIP the emulation stopped at is one of the observables.
`--mutation-check` plants one defect per observable in the model and requires
each of them to be caught.

The rows and columns the oracle runs stay at 16 or below, so the accumulator
stays non-negative for those arguments and the `CDQ` / `AND 0xffff` adjustment
gives the byte a plain shift gives.  d2d has no counterpart of these functions.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ALLOC = 0x517993               # the VirtualAlloc wrapper, entered with the size in ECX
WORD_BASE = 0x7B5C10           # the dword base FUN_00475c40 stores
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 12       # the return address, the row count, the column count
GUARD = 0x20                   # the sentinel window below the frame
GUARD_AT = ENTRY_ESP - 0x60
ARENA = 0x8000                 # the arena the allocation hook answers from
ARENA_BASE = emu.HEAP          # the arena is the first block emu.Emu hands out
LIMIT = 16                     # the rows and the columns stay at 16 or below
MAX_WRITE = 4 * LIMIT * LIMIT * (LIMIT + 1)        # the most bytes a case writes
CALL_LIMIT = 2000000
KEPT = ("ebx", "esi", "edi", "ebp")

SENTINEL = bytes((i * 37 + 11) & 0xFF for i in range(ARENA))
GUARD_FILL = bytes((i * 91 + 5) & 0xFF for i in range(GUARD))

Spec = namedtuple("Spec", "address name size fault_eip word_base")

SPECS = (
    Spec(0x475B80, "view_ramp_bytes",
         lambda rows, columns: (rows * rows * columns + 3) & 0xFFFFFFFF,
         0x475BCB, 0),
    Spec(0x475C40, "view_ramp_dwords",
         lambda rows, columns: (rows * rows * (columns + 1) * 4) & 0xFFFFFFFF,
         0x475C9E, WORD_BASE),
)


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def trunc_div(numerator, divisor):
    """x86 IDIV: the quotient truncates towards zero."""
    quotient = abs(numerator) // abs(divisor)
    return -quotient if (numerator < 0) != (divisor < 0) else quotient


def ramp_byte(accumulator, mutation=None):
    word = signed(accumulator)
    shift = 8 if mutation == "shift_eight" else 16
    adjust = 0xFFFF if word < 0 and shift == 16 else 0
    return ((word + adjust) >> shift) & 0xFF


class Rig:
    """One emulator with 0x517993 hooked; each case answers with one random
    address inside the arena and enters the kept registers with random values."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.arena = self.machine.alloc(ARENA)
        if self.arena != ARENA_BASE:
            raise SystemExit(f"the arena is at {self.arena:08x}, not {ARENA_BASE:08x}")
        self.sizes = []
        self.answer = self.arena
        self.machine.hook(ALLOC, self.allocate, 0)

    def allocate(self, machine):
        self.sizes.append(machine.mu.reg_read(UC_X86_REG_ECX))
        return self.answer

    def roll(self):
        """The address the hook answers with and the kept register values, drawn
        before the call so the model can be built from them."""
        span = (ARENA - MAX_WRITE - 0x40) // 16
        answer = ARENA_BASE + 16 * self.rng.randint(0, span)
        kept = {name: self.rng.getrandbits(32) for name in KEPT}
        return answer, kept

    def run(self, spec, case, answer, kept):
        machine = self.machine
        rows, columns = case
        self.sizes = []
        self.answer = answer
        machine.mu.mem_write(self.arena, SENTINEL)
        machine.mu.mem_write(GUARD_AT, GUARD_FILL)
        try:
            machine.call(spec.address, rows, columns, regs=kept, limit=CALL_LIMIT)
        except RuntimeError:
            pass                     # unicorn reports the IDIV fault, or not, and the EIP says it
        mu = machine.mu
        eip = mu.reg_read(UC_X86_REG_EIP)
        fault = 0 if eip == emu.RET_MAGIC else eip
        returned = esp = registers = None
        if not fault:
            returned = mu.reg_read(UC_X86_REG_EAX)
            esp = mu.reg_read(UC_X86_REG_ESP)
            registers = tuple(mu.reg_read(reg) for reg in
                              (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP))
        return {
            "sizes": tuple(self.sizes),
            "fault": fault,
            "returned": returned,
            "esp": esp,
            "kept": registers,
            "eip": eip,
            "arena": machine.read(self.arena, ARENA),
            "stack": machine.read(GUARD_AT, GUARD) + machine.read(ENTRY_ESP, 12),
        }


def fixed_cases():
    """(rows, columns): both sides of the row test, the column count the IDIV
    divides by, and the domain cap on both arguments."""
    return [
        (0, 0), (0, 8),               # the row test takes its arm: nothing written
        (1, 0),                       # the column count that faults the IDIV
        (1, 1), (1, 8),               # one row, one column and eight
        (2, 1),                       # one column, so the quotient is never used
        (3, 2),                       # rows above columns
        (8, 3),                       # columns above rows
        (16, 16),                     # the cap on both
    ]


def random_case(rng):
    rows = rng.choice([0, 1, 2, rng.randint(0, LIMIT)])
    columns = rng.choice([0, 1, rng.randint(1, LIMIT)])
    return (rows, columns)


def table(spec, rows, columns, mutation=None):
    """The values the accumulator steps produce, serialised the way the block
    stores them, from the arguments and the disassembly."""
    values = []
    for row in range(rows):
        base = (row << 16) & 0xFFFFFFFF
        for block in range(rows):
            numerator = (block - row) * 0x10000
            if mutation == "quotient_block_plus_one":
                numerator += 0x10000                                   # bug: the next block
            elif mutation == "quotient_of_row":
                numerator = -row * 0x10000                             # bug: the block term dropped
            if mutation == "quotient_unsigned":
                quotient = (numerator & 0xFFFFFFFF) // columns         # bug: read unsigned
            elif mutation == "quotient_zero":
                quotient = 0                                           # bug: the step is not added
            else:
                quotient = trunc_div(numerator, columns)
            accumulator = base
            if mutation == "base_shift_eight":
                accumulator = (row << 8) & 0xFFFFFFFF                  # bug: the wrong shift
            for _ in range(columns):
                values.append(ramp_byte(accumulator, mutation))
                accumulator = (accumulator + quotient) & 0xFFFFFFFF
            if spec.word_base:
                values.append(values[-1])          # the dword after the block repeats the last step
    if mutation == "last_element_dropped":
        del values[-1]                                                    # bug: the last value is skipped
    if mutation == "column_byte":
        values = [columns & 0xFF] * len(values)                           # bug: the column count
    if not spec.word_base:
        return bytes(values)
    base = 0x7B5C00 if mutation == "word_base_low" else spec.word_base    # bug: the wrong constant
    shift = 0 if mutation == "word_byte_shift" else 8                     # bug: the byte unshifted
    if mutation == "trailing_dropped":
        values = values[:-rows]                                           # bug: one dword per row less
    return b"".join(struct.pack("<I", (base + (value << shift)) & 0xFFFFFFFF) for value in values)


def model(spec, case, answer, kept, mutation=None):
    """What the function should do, from the disassembly and the inputs only.
    Nothing here is read back from the run."""
    rows, columns = case
    if mutation == "arguments_swapped":
        rows, columns = columns, rows                 # bug: the two stack words exchanged
    if rows > LIMIT or columns > LIMIT:
        raise ValueError(f"case {case!r} is outside the domain ({LIMIT} at most)")
    size = spec.size(rows, columns)
    arena = bytearray(SENTINEL)
    want = {
        "sizes": (size,),
        "fault": 0,
        "returned": answer,
        "esp": SP_INIT,
        "kept": tuple(kept[name] for name in KEPT),
        "arena": bytes(arena),
        "stack": GUARD_FILL + struct.pack("<III", emu.RET_MAGIC, rows, columns),
    }
    if mutation == "alloc_plus_one":
        want["sizes"] = ((size + 1) & 0xFFFFFFFF,)      # bug: the + 3 is a + 4
    elif mutation == "alloc_zero":
        want["sizes"] = (0,)                            # bug: nothing is asked for
    elif mutation == "size_of_sibling":
        other = next(s for s in SPECS if s.address != spec.address)
        want["sizes"] = (other.size(rows, columns),)    # bug: the other row table's product
    if rows == 0:
        # CMP ESI,0; JBE takes the epilogue: the block keeps the sentinel.
        if mutation == "zero_rows_write_row":
            place(arena, answer, b"\0" * columns)       # bug: a block is filled anyway
            want["arena"] = bytes(arena)
        return want
    if columns == 0:
        # The IDIV faults, so the TEST; JBE arm is out of reach.
        want["fault"] = spec.fault_eip
        want["returned"] = want["esp"] = want["kept"] = None
        if mutation == "column_guard_skips_row":
            want["fault"] = 0                           # bug: that guard is believed to work
            want["returned"] = answer
            want["esp"] = SP_INIT
            want["kept"] = tuple(kept[name] for name in KEPT)
        return want
    out = table(spec, rows, columns, mutation)
    base = ARENA_BASE if mutation == "arena_base" else answer     # bug: the arena, not the pointer
    if mutation == "element_offset_one":
        base += 4 if spec.word_base else 1                 # bug: one element further on
    place(arena, base, out)
    want["arena"] = bytes(arena)
    if mutation == "return_zero":
        want["returned"] = 0                               # bug: EAX is 0 at the ret
    elif mutation == "frame_not_popped":
        want["esp"] = ENTRY_ESP                            # bug: the RET 0x8 ignored
    elif mutation == "edi_clobbered":
        want["kept"] = (want["kept"][0], want["kept"][1], 0, want["kept"][3])
    return want


def place(arena, address, data):
    offset = address - ARENA_BASE
    arena[offset:offset + len(data)] = data


def short(value):
    return f"<{len(value)} bytes>" if isinstance(value, bytes) else repr(value)


def report(number, spec, case, key, got, want):
    where = f"case {number} FUN_{spec.address:08x} inputs={case!r} {key}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(max(len(got), len(want))):
            a = got[index] if index < len(got) else None
            b = want[index] if index < len(want) else None
            if a != b:
                return f"{where}: offset {index} got={a} want={b} (lengths {len(got)}/{len(want)})"
    return f"{where}: got={short(got)} want={short(want)}"


MUTATIONS = (
    "alloc_plus_one", "alloc_zero", "size_of_sibling", "arguments_swapped",
    "zero_rows_write_row", "column_guard_skips_row", "quotient_block_plus_one",
    "quotient_of_row", "quotient_unsigned", "quotient_zero", "base_shift_eight",
    "shift_eight", "last_element_dropped", "column_byte", "word_base_low",
    "word_byte_shift", "trailing_dropped", "element_offset_one", "arena_base",
    "return_zero", "frame_not_popped", "edi_clobbered",
)


def check(rig, seed, count, mutation=None):
    """The fixed cases then random ones; a message on the first difference
    between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        for spec in SPECS:
            answer, kept = rig.roll()
            got = rig.run(spec, case, answer, kept)
            want = model(spec, case, answer, kept, mutation)
            for key in ("sizes", "fault", "returned", "esp", "kept", "arena", "stack"):
                if got[key] != want[key]:
                    return report(number, spec, case, key, got[key], want[key])
            if want["returned"] is not None and got["eip"] != emu.RET_MAGIC:
                return f"case {number} FUN_{spec.address:08x} inputs={case!r} did not return: eip={got['eip']:08x}"
            if want["returned"] is None and got["eip"] == emu.RET_MAGIC:
                return f"case {number} FUN_{spec.address:08x} inputs={case!r} returned although the model faults"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for {', '.join(spec.name for spec in SPECS)}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:150]}")


if __name__ == "__main__":
    main()