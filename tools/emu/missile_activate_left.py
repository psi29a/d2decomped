# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's range-left read FUN_0064a640 (missile_activate_left)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python missile_activate_left.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0064a640

    0064a640  PUSH EBP                       ; stdcall one stack word, RET 0x4
    0064a641  MOV EBP,ESP
    0064a643  MOV EAX,dword ptr [EBP + 0x8]  ; the missile unit
    0064a646  TEST EAX,EAX
    0064a648  JZ 0x0064a65e                  ; a null unit answers 0 without reading
    0064a64a  CMP dword ptr [EAX],0x3        ; the unit type, exactly 3
    0064a64d  JNZ 0x0064a65e
    0064a64f  MOV EAX,dword ptr [EAX + 0x14] ; its missile data block
    0064a652  TEST EAX,EAX
    0064a654  JZ 0x0064a65e
    0064a656  MOVSX EAX,word ptr [EAX + 0x8] ; Range left, sign extended from its word
    0064a65a  POP EBP
    0064a65b  RET 0x4
    0064a65e  XOR EAX,EAX
    0064a660  POP EBP
    0064a661  RET 0x4

(`Disasm 0064A640..0064A690`, 36 bytes, read on 2026-12-21.) The three gates are the
same as `FUN_0064a300`'s, with the word at data +0x8 instead of +0xe. missiles.md:728
reads this as "Range left" and its caller `FUN_005ae1f0` compares it against
`FUN_0064a380` (data +0x10) to answer whether a missile has flown past its range,
which is why the sign matters: a negative word reads as less than anything positive.
names.tsv:3713 says the same in a line.

A case builds a unit block and, when it has one, its data block, both filled with a
byte pattern so any write shows, and calls the function on the unit. The
observables are EAX at the `RET`, ESP there (the argument cleaned), ECX and EDX
left as they came, EBX/ESI/EDI still zero and every byte of both blocks after. A
null unit is one case: that path reads no memory, which matters because the
emulator has no page at address 0. `--mutation-check` plants one defect at a time
in the model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64A640
TYPE = 3                          # the unit type this read accepts, CMP dword ptr [EAX],0x3
UNIT_SIZE = 0x40
DATA_SIZE = 0x60
UNIT_TYPE_OFF = 0x0               # the unit's type word
UNIT_DATA_OFF = 0x14              # the pointer to its missile data block
RANGE_LEFT = 0x8                  # data + 0x8, the word this function answers
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
ECX_IN, EDX_IN = 0xC0FFEE11, 0xD2D2BEEF     # values the function must leave alone
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


UNIT_FILL = fill(UNIT_SIZE, 0x37)
DATA_FILL = fill(DATA_SIZE, 0xA5)


def sign_extend(value, bits):
    """What a MOVSX of `bits` wide would leave in EAX."""
    value &= (1 << bits) - 1
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def word_at(block, offset):
    """The unsigned word a block holds at `offset`."""
    return block[offset] | (block[offset + 1] << 8)


class Case:
    """One unit block: its type word, whether it has a data block and the frame word
    at data + 0xe. `kind is None` is the null argument."""

    def __init__(self, kind=TYPE, has_data=True, left=0):
        self.kind = kind
        self.has_data = has_data
        self.left = left

    def __repr__(self):
        if self.kind is None:
            return "null"
        return (f"type={self.kind:#x}, data={'yes' if self.has_data else 'no'}, "
                f"range_left={self.left & 0xFFFF:#x}")


class Pointers:
    """The two blocks a case laid out; both are 0 when the case did not make them."""

    def __init__(self, unit=0, data=0):
        self.unit = unit
        self.data = data

    def __repr__(self):
        return f"unit={self.unit:#x}, data={self.data:#x}"


class Rig:
    """One emulator; every case lays out its own blocks and calls the function."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, case):
        """Build the unit (and its data block), call FUN_0064a300 on it and report
        what the run left behind."""
        machine = self.machine
        unit = data = 0
        if case.kind is not None:
            unit = machine.alloc(UNIT_SIZE + 16)
            machine.mu.mem_write(unit, bytes(UNIT_FILL))
            machine.w32(unit + UNIT_TYPE_OFF, case.kind)
            if case.has_data:
                data = machine.alloc(DATA_SIZE + 16)
                machine.mu.mem_write(data, bytes(DATA_FILL))
                machine.mu.mem_write(data + RANGE_LEFT, (case.left & 0xFFFF).to_bytes(2, "little"))
            machine.w32(unit + UNIT_DATA_OFF, data)

        returned = machine.call(FUNC, unit if unit else 0, ecx=ECX_IN, edx=EDX_IN, limit=CALL_LIMIT)
        read = machine.mu.reg_read
        return {
            "addresses": Pointers(unit, data),
            "eax": returned,
            "esp": read(UC_X86_REG_ESP),
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "other_registers": tuple(read(register) for register in (UC_X86_REG_EBX, UC_X86_REG_ESI,
                                                                     UC_X86_REG_EDI)),
            "unit": bytes(machine.read(unit, UNIT_SIZE)) if unit else b"",
            "data": bytes(machine.read(data, DATA_SIZE)) if data else b"",
        }


def unit_bytes(case, addresses):
    """The bytes the case leaves in its unit block."""
    if case.kind is None:
        return b""
    block = bytearray(UNIT_FILL)
    block[UNIT_TYPE_OFF:UNIT_TYPE_OFF + 4] = (case.kind & MASK32).to_bytes(4, "little")
    block[UNIT_DATA_OFF:UNIT_DATA_OFF + 4] = (addresses.data & MASK32).to_bytes(4, "little")
    return bytes(block)


def data_bytes(case, addresses):
    """The bytes the case leaves in its data block."""
    if not case.has_data or case.kind is None:
        return b""
    block = bytearray(DATA_FILL)
    left = case.left & 0xFFFF
    block[RANGE_LEFT:RANGE_LEFT + 2] = left.to_bytes(2, "little")
    return bytes(block)


def answer_of(case, addresses, mutation):
    """The dword a model answers for a unit that passed both gates."""
    data = bytearray(data_bytes(case, addresses))
    if mutation == "reads_the_unit_word":              # the hop through +0x14 dropped
        data = bytearray(unit_bytes(case, addresses)) or data
    left = word_at(data, RANGE_LEFT)
    if mutation == "zero_extended_word":               # a MOVZX instead of a MOVSX
        return left
    if mutation == "low_byte_sign_extended":           # only the low byte sign extended
        return sign_extend(left & 0xFF, 8)
    if mutation == "word_from_the_dword":              # the dword at +0x8, not its word
        value = (data[RANGE_LEFT] | (data[RANGE_LEFT + 1] << 8)
                 | (data[RANGE_LEFT + 2] << 16) | (data[RANGE_LEFT + 3] << 24))
        return sign_extend(value, 32)
    if mutation == "reads_plus_a":                     # the word after it
        return sign_extend(word_at(data, RANGE_LEFT + 2), 16)
    if mutation == "reads_the_range_word":             # data +0x10, FUN_0064a380's read
        return sign_extend(word_at(data, RANGE_LEFT + 8), 16)
    return sign_extend(left, 16)


def model(case, addresses, mutation=None):
    """What FUN_0064a640 answers: the Range left word at data +0x8 of a unit whose
    first dword is 3 and whose +0x14 points at that block, sign extended; 0 for a
    failed gate."""
    if case.kind is None:                              # a null unit reads no memory
        answer = 1 if mutation == "null_unit_answers_one" else 0
    elif case.kind != TYPE and mutation != "type_gate_dropped":
        answer = 0
    elif not case.has_data:                            # a port reporting the missile answers 1
        answer = 1 if mutation == "no_data_answers_one" else 0
    else:
        answer = answer_of(case, addresses, mutation)

    return {
        "addresses": addresses,
        "eax": answer & MASK32,
        "esp": SP_TOP + (4 if mutation == "ret_cleans_two_words" else 0),
        "ecx": ECX_IN,
        "edx": EDX_IN,
        "other_registers": (0, 0, 0),
        "unit": unit_bytes(case, addresses),
        "data": data_bytes(case, addresses),
    }


MUTATIONS = (
    "null_unit_answers_one", "type_gate_dropped", "no_data_answers_one", "reads_the_unit_word",
    "zero_extended_word", "low_byte_sign_extended", "word_from_the_dword", "reads_plus_a",
    "reads_the_range_word", "ret_cleans_two_words",
)

KEYS = ("eax", "esp", "ecx", "edx", "other_registers", "unit", "data")


def fixed_cases():
    """A null unit, each gate failing on its own way, the type read as a byte, a range
    word above and below zero, an all-ones word, one whose low byte alone reads wrong
    and one where data +0x10 differs from it."""
    return (
        Case(kind=None),                                            # the null argument
        Case(kind=0, left=0x2A),                                    # type 0
        Case(kind=2, left=0x2A),                                    # type 2, one below
        Case(kind=4, left=0x2A),                                    # type 4, one above
        Case(kind=0x103, left=0x2A),                                # the low byte is 3
        Case(has_data=False, left=0x2A),                            # a missile with no data block
        Case(left=0),                                               # nothing stored
        Case(left=1),                                               # one unit of range left
        Case(left=0x8000),                                          # the most negative word
        Case(left=0xFFFF),                                          # -1
        Case(left=0x00FF),                                          # 255: the low byte alone reads -1
        Case(left=0x7FFF),                                          # the largest positive word
    )


def random_case(rng):
    kind = rng.choice((None, 0, 2, 3, 3, 4, 0x103, rng.getrandbits(32)))
    left = rng.choice((0, 1, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF, rng.getrandbits(16)))
    return Case(kind, rng.randrange(6) != 0, left)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got["addresses"], mutation)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} missile_activate_left")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()