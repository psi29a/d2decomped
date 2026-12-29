# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sound row lookup FUN_00481860 (sound_row) against a
model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python sound_row.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00481860

    00481860  MOV EAX,ECX                    ; thiscall: ECX the Sounds.txt index
    00481862  MOV ECX,dword ptr [0x007bc9a0] ; the table's records
    00481868  TEST ECX,ECX
    0048186a  JZ 0x00481881                  ; no table: 0
    0048186c  TEST EAX,EAX
    0048186e  JL 0x00481881                  ; a negative index, signed
    00481870  CMP EAX,dword ptr [0x007bc9a4] ; the record count, signed
    00481876  JGE 0x00481881
    00481878  IMUL EAX,EAX,0x8e              ; imm32: measured +0x8e, not -114
    0048187e  ADD EAX,ECX
    00481880  RET
    00481881  XOR EAX,EAX
    00481883  RET

(`Disasm 00481860..004818A0`, 36 bytes, read on 2026-12-21; `IMUL` measured by
running it: index 1 answers table + 0x8e.) Two things worth recording: the index
moves into EAX first, so ECX comes back holding the table pointer (or 0) rather
than what the caller passed, and nothing but those two registers is written.
sound.md:61 and names.tsv:1039 describe the same lookup; sound.md also has its
sibling `FUN_00481890`, and sample-slot-sweep.md:25 notes that a caller reads the
row's +0x3e without testing it, so an out-of-range index faults there.

`XrefsTo 00481860` lists 27 call sites in 0x4b9..0x4ba and elsewhere, all of them
ported callers of the sound code; d2d's counterpart is `d2d_sound_row`.

A case points DAT_007bc9a0 at a block it filled with a pattern (or leaves it null),
sets the count at DAT_007bc9a4 and calls with its own index in ECX. The observables
are EAX at the `RET`, ESP there, ECX after the call, EDX/EBX/ESI/EDI left as they
came, the five dwords around the two globals and every byte of the block.
`--mutation-check` plants one defect at a time in the model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x481860
TABLE = 0x7BC9A0                        # DAT_007bc9a0, the Sounds.txt records
COUNT = 0x7BC9A4                        # DAT_007bc9a4, how many there are
STRIDE = 0x8E                           # the record size (IMUL imm32)
BLOCK_SIZE = 0x80                       # what an index can reach in this oracle
NEIGHBOUR_LOW, NEIGHBOUR_HIGH = 0xC1C0FFEE, 0xD2D20DD1
RECORD_WORD = 0x64                      # the block's first dword: a count that is not the count
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
EDX_IN, EBX_IN, ESI_IN, EDI_IN = 0xA1B2C3D4, 0xE5E6F7F8, 0x9A9BACBD, 0xCED0D1D2
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


BLOCK_FILL = fill(BLOCK_SIZE, 0x43)


def block_bytes():
    """The bytes a case leaves in its block: the pattern with the first word replaced."""
    block = bytearray(BLOCK_FILL)
    block[0:4] = RECORD_WORD.to_bytes(4, "little")
    return bytes(block)


class Case:
    """One lookup: whether the table is present, how many records it holds and the
    index asked for."""

    def __init__(self, count=16, ident=0, has_table=True):
        self.count = count
        self.ident = ident
        self.has_table = has_table

    def __repr__(self):
        return (f"table={'yes' if self.has_table else 'no'}, count={self.count:#x}, "
                f"id={self.ident & MASK32:#x}")


class Rig:
    """One emulator; every case seeds the two globals and its own block."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, case):
        """Seed the table pointer and the count, call FUN_00481860 with `ident` in
        ECX and report what the run left behind."""
        machine = self.machine
        machine.w32(TABLE - 4, NEIGHBOUR_LOW)
        machine.w32(COUNT + 4, NEIGHBOUR_HIGH)
        machine.w32(COUNT, case.count & MASK32)

        block = machine.alloc(BLOCK_SIZE + 16) if case.has_table else 0
        machine.w32(TABLE, block)
        if block:
            machine.mu.mem_write(block, bytes(BLOCK_FILL))
            machine.w32(block, RECORD_WORD)       # a first word that is not the record count

        returned = machine.call(FUNC, ecx=case.ident & MASK32,
                                regs={"edx": EDX_IN, "ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN},
                                limit=CALL_LIMIT)
        read = machine.mu.reg_read
        return {
            "table": block,
            "eax": returned,
            "esp": read(UC_X86_REG_ESP),
            "ecx": read(UC_X86_REG_ECX),
            "caller_registers": tuple(read(register) for register in (UC_X86_REG_EDX, UC_X86_REG_EBX,
                                                                     UC_X86_REG_ESI, UC_X86_REG_EDI)),
            "globals": tuple(machine.r32(TABLE - 4 + 4 * index) for index in range(4)),
            "block": bytes(machine.read(block, BLOCK_SIZE)) if block else b"",
        }


def as_signed(value):
    """A dword read as the signed compare the function does."""
    value &= MASK32
    return value - (1 << 32) if value >> 31 else value


def stride_of(mutation):
    """The record size a model multiplies the index by."""
    return {"stride_0x90": STRIDE + 2, "stride_doubled": 2 * STRIDE}.get(mutation, STRIDE)


def model(case, got, mutation=None):
    """What FUN_00481860 answers: the record at table + id * 0x8e for an index in
    0 .. count - 1 of a present table, and 0 otherwise."""
    table = got["table"] if case.has_table else 0
    bound = as_signed(RECORD_WORD if mutation == "count_from_the_record" else case.count)
    ident = as_signed(case.ident)

    if not table and mutation == "null_table_answers_one":
        answer = 1
    else:
        low_ok = mutation == "negative_id_accepted" or ident >= 0      # the signed test
        high_ok = ident <= bound if mutation == "count_included" else ident < bound
        inside = table != 0 and low_ok and high_ok
        row = (case.ident & MASK32) * stride_of(mutation)
        answer = (row + table) & MASK32 if inside else 0
        if mutation == "base_dropped" and inside:                     # the table left out
            answer = row & MASK32

    return {
        "table": got["table"],
        "eax": answer,
        "esp": SP_TOP,
        "ecx": case.ident & MASK32 if mutation == "ecx_survives" else table,
        "caller_registers": (EDX_IN, EBX_IN, ESI_IN, EDI_IN),
        "globals": (NEIGHBOUR_LOW, table, case.count & MASK32, NEIGHBOUR_HIGH),
        "block": block_bytes() if case.has_table else b"",
    }


MUTATIONS = (
    "null_table_answers_one", "negative_id_accepted", "count_included", "stride_0x90",
    "stride_doubled", "base_dropped", "count_from_the_record", "ecx_survives",
)

KEYS = ("eax", "esp", "ecx", "caller_registers", "globals", "block")


def fixed_cases():
    """No table, a negative index, the index one past the count, the first and last
    records of a table, an empty table, an index inside a record count read from the
    block instead of the global, and a large table with a mid index."""
    return (
        Case(count=16, ident=3, has_table=False),                       # the table is absent
        Case(count=16, ident=-1),                                       # one below the first record
        Case(count=16, ident=-0x80000000),                              # the most negative index
        Case(count=16, ident=16),                                       # the count itself
        Case(count=16, ident=0),                                        # the first record
        Case(count=16, ident=15),                                       # the last one
        Case(count=0, ident=0),                                         # an empty table
        Case(count=16, ident=20),                                       # past a count read from +0
        Case(count=0x7FFFFFFF, ident=1000),                             # a bound at the top of signed
        Case(count=0x80000000, ident=-1),                               # a negative count: nothing fits
    )


def random_case(rng):
    count = rng.choice((0, 1, 2, 16, 255, 0x7FFFFFFF, 0x80000000, rng.getrandbits(32)))
    ident = rng.choice((-3, -1, 0, 1, count & MASK32, (count + 1) & MASK32,
                        rng.getrandbits(31), rng.getrandbits(32)))
    return Case(count=count, ident=ident, has_table=rng.randrange(8) != 0)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} sound_row")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()