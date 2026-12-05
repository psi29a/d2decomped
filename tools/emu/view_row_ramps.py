# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00475b80 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python view_row_ramps.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00475b80

`FUN_00475b80` (0x475b80..0x475c21, 161 bytes, disassembled 2026-12-05) fills a
table of `rows * rows * columns` bytes, the size it asks the allocator for less
the 3.  Its two arguments come off the stack and the callee cleans them
(`RET 0x8`), so the caller leaves nothing behind:

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x18; PUSH EBX; PUSH ESI; PUSH EDI
    EBX = [EBP+0xc]        ; the column count
    ESI = [EBP+0x8]        ; the row count
    ECX = ESI * ESI * EBX + 3
    CALL 0x517993          ; the VirtualAlloc wrapper, a plain RET: PUSH 0x40,
                           ; PUSH 0x3000, PUSH ECX, PUSH 0, CALL, RET
    EAX -> [EBP-0x18]; EDI = EAX
    [EBP-0x8] = 0; CMP ESI,0; JBE the epilogue      ; a zero row count writes nothing
    [EBP-0xc] = 0          ; the numerator base, down 0x10000 per row
  row loop, row = 0..rows-1 ([EBP-0x8] counts up, JC while row < rows):
    [EBP-0x14] = ECX = row << 16       ; the accumulator base of this row
    [EBP-0x4] = [EBP-0xc]              ; the numerator base of this row
    [EBP-0x10] = ESI = rows            ; the block counter of this row
  block loop, block = 0..rows-1 ([EBP-0x10] counts down, JNZ 0x475bc7):
    EAX = [EBP-0x4]; CDQ; IDIV EBX; ESI = EAX       ; the quotient, once per block
    TEST EBX,EBX; JBE past the block     ; the IDIV just above faults on a zero
                                         ; column count first, so that arm is
                                         ; out of reach for the arguments here
    columns times (SUB EBX,1; JNZ 0x475bd3 back into the body, so EBX counts the
    columns and the quotient stays the one this block computed):
        EAX = ECX + (ECX < 0 ? 0xffff : 0); EAX = EAX >> 16; [EDI++] = AL
        ECX += ESI
    EBX = [EBP+0xc]; ECX = [EBP-0x14]    ; the columns back, the accumulator reset
    [EBP-0x4] += 0x10000                 ; the numerator of the next block
  end of the block loop: [EBP-0xc] -= 0x10000; row += 1; JC the row loop
  epilogue: EAX = [EBP-0x18]; POP EDI; POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0x8

So byte `(row * rows + block) * columns + k` is `((row << 16) + k * quotient)
>> 16` taken as a byte, the quotient being `(block - row) * 0x10000 / columns`
truncated towards zero, and the write pointer runs from the allocated block to
its end.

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
gives the byte a plain shift gives.  d2d has no counterpart of this function.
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
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 12       # the return address, the row count, the column count
GUARD = 0x20                   # the sentinel window below the frame
GUARD_AT = ENTRY_ESP - 0x60
ARENA = 0x8000                 # the arena the allocation hook answers from
ARENA_BASE = emu.HEAP          # the arena is the first block emu.Emu hands out
MAX_WRITE = 16 * 16 * 16       # the most bytes a case of this domain writes
LIMIT = 16                     # the rows and the columns stay at 16 or below
CALL_LIMIT = 2000000
KEPT = ("ebx", "esi", "edi", "ebp")

SENTINEL = bytes((i * 37 + 11) & 0xFF for i in range(ARENA))
GUARD_FILL = bytes((i * 91 + 5) & 0xFF for i in range(GUARD))

Spec = namedtuple("Spec", "address name size fault_eip")

SPECS = (
    Spec(0x475B80, "view_ramp_bytes",
         lambda rows, columns: (rows * rows * columns + 3) & 0xFFFFFFFF,
         0x475BCB),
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


def table(rows, columns, mutation=None):
    """The bytes the table holds, from the arguments and the disassembly."""
    out = bytearray()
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
                out.append(ramp_byte(accumulator, mutation))
                accumulator = (accumulator + quotient) & 0xFFFFFFFF
    if mutation == "last_element_dropped":
        del out[-1]                                                    # bug: the last byte is skipped
    if mutation == "column_byte":
        out = bytearray([columns & 0xFF]) * len(out)                   # bug: the column count
    return bytes(out)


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
    if rows == 0:
        # CMP ESI,0; JBE takes the epilogue: the table keeps the sentinel.
        if mutation == "zero_rows_write_row":
            place(arena, answer, b"\0" * columns)       # bug: a block is filled anyway
            want["arena"] = bytes(arena)
        return want
    if columns == 0:
        # IDIV EBX faults, so the TEST EBX,EBX; JBE arm is out of reach.
        want["fault"] = spec.fault_eip
        want["returned"] = want["esp"] = want["kept"] = None
        if mutation == "column_guard_skips_row":
            want["fault"] = 0                           # bug: that guard is believed to work
            want["returned"] = answer
            want["esp"] = SP_INIT
            want["kept"] = tuple(kept[name] for name in KEPT)
        return want
    out = table(rows, columns, mutation)
    base = ARENA_BASE if mutation == "arena_base" else answer     # bug: the arena, not the pointer
    if mutation == "element_offset_one":
        base += 1                                          # bug: one byte further on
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
    "alloc_plus_one", "alloc_zero", "arguments_swapped", "zero_rows_write_row",
    "column_guard_skips_row", "quotient_block_plus_one", "quotient_of_row",
    "quotient_unsigned", "quotient_zero", "base_shift_eight", "shift_eight",
    "last_element_dropped", "column_byte", "element_offset_one", "arena_base",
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