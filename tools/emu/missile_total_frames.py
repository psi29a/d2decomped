# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's missile frame count FUN_0064a300 (missile_total_frames)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python missile_total_frames.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0064a300

    0064a300  PUSH EBP                       ; stdcall one stack word, RET 0x4
    0064a301  MOV EBP,ESP
    0064a303  MOV EAX,dword ptr [EBP + 0x8]  ; the missile unit
    0064a306  TEST EAX,EAX
    0064a308  JZ 0x0064a31e                  ; a null unit answers 0 without reading
    0064a30a  CMP dword ptr [EAX],0x3        ; the unit type, exactly 3
    0064a30d  JNZ 0x0064a31e
    0064a30f  MOV EAX,dword ptr [EAX + 0x14] ; its missile data block
    0064a312  TEST EAX,EAX
    0064a314  JZ 0x0064a31e
    0064a316  MOVSX EAX,word ptr [EAX + 0xe] ; the frame count, sign extended from its word
    0064a31a  POP EBP
    0064a31b  RET 0x4
    0064a31e  XOR EAX,EAX
    0064a320  POP EBP
    0064a321  RET 0x4

(`Disasm 0064A300..0064A340`, 36 bytes, read on 2026-12-21.) The gates are the same
three as `FUN_0064a780`'s next door but the read is `MOVSX` of a word at an odd
offset, so the answer ranges over signed values; missiles.md:390 has one caller
taking it as "the missile's frames". names.tsv:3707 says the same in a line, and
tools/emu/wobble_route.py hooks it as "the range" without checking its answer.

`XrefsTo 0064a300` lists seven sites (0x4cda0b, 0x4e2ee1, 0x4d289a among them),
all in ported missile code.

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
FUNC = 0x64A300
TYPE = 3                          # the unit type this read accepts, CMP dword ptr [EAX],0x3
UNIT_SIZE = 0x40
DATA_SIZE = 0x60
UNIT_TYPE_OFF = 0x0               # the unit's type word
UNIT_DATA_OFF = 0x14              # the pointer to its missile data block
FRAMES = 0xE                      # data + 0xe, the word this function answers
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

    def __init__(self, kind=TYPE, has_data=True, frames=0):
        self.kind = kind
        self.has_data = has_data
        self.frames = frames

    def __repr__(self):
        if self.kind is None:
            return "null"
        return (f"type={self.kind:#x}, data={'yes' if self.has_data else 'no'}, "
                f"frames={self.frames & 0xFFFF:#x}")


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
                machine.mu.mem_write(data + FRAMES, (case.frames & 0xFFFF).to_bytes(2, "little"))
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
    frames = case.frames & 0xFFFF
    block[FRAMES:FRAMES + 2] = frames.to_bytes(2, "little")
    return bytes(block)


def answer_of(case, addresses, mutation):
    """The dword a model answers for a unit that passed both gates."""
    data = bytearray(data_bytes(case, addresses))
    if mutation == "reads_the_unit_word":              # the hop through +0x14 dropped
        data = bytearray(unit_bytes(case, addresses)) or data
    frames = word_at(data, FRAMES)
    if mutation == "zero_extended_word":               # a MOVZX instead of a MOVSX
        return frames
    if mutation == "low_byte_sign_extended":           # only the low byte sign extended
        return sign_extend(frames & 0xFF, 8)
    if mutation == "word_from_the_dword":              # the dword at +0xe, not its word
        value = data[FRAMES] | (data[FRAMES + 1] << 8) | (data[FRAMES + 2] << 16) | (data[FRAMES + 3] << 24)
        return sign_extend(value, 32)
    if mutation == "reads_plus_10":                    # the word after it
        return sign_extend(word_at(data, FRAMES + 2), 16)
    if mutation == "reads_plus_c":                     # the word before it
        return sign_extend(word_at(data, FRAMES - 2), 16)
    return sign_extend(frames, 16)


def model(case, addresses, mutation=None):
    """What FUN_0064a300 answers: the frame word at data + 0xe of a unit whose first
    dword is 3 and whose +0x14 points at that block, sign extended; 0 for a failed
    gate."""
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
    "zero_extended_word", "low_byte_sign_extended", "word_from_the_dword", "reads_plus_10",
    "reads_plus_c", "ret_cleans_two_words",
)

KEYS = ("eax", "esp", "ecx", "edx", "other_registers", "unit", "data")


def fixed_cases():
    """A null unit, each gate failing on its own way, the type read as a byte, a frame
    word above and below zero, an all-ones word and one that would differ if the
    neighbouring word were read."""
    return (
        Case(kind=None),                                            # the null argument
        Case(kind=0, frames=0x2A),                                  # type 0
        Case(kind=2, frames=0x2A),                                  # type 2, one below
        Case(kind=4, frames=0x2A),                                  # type 4, one above
        Case(kind=0x103, frames=0x2A),                              # the low byte is 3
        Case(has_data=False, frames=0x2A),                          # a missile with no data block
        Case(frames=0),                                             # no frames stored
        Case(frames=1),                                             # one frame
        Case(frames=0x8000),                                        # the most negative word
        Case(frames=0xFFFF),                                        # -1
        Case(frames=0x00FF),                                        # 255: the low byte alone would read -1
        Case(frames=0x7FFF),                                        # the largest positive word
    )


def random_case(rng):
    kind = rng.choice((None, 0, 2, 3, 3, 4, 0x103, rng.getrandbits(32)))
    frames = rng.choice((0, 1, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF, rng.getrandbits(16)))
    return Case(kind, rng.randrange(6) != 0, frames)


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} missile_total_frames")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()