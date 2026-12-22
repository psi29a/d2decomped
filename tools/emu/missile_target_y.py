# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's missile target-Y read FUN_0064a780 (missile_target_y)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python missile_target_y.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0064a780

    0064a780  PUSH EBP
    0064a781  MOV EBP,ESP
    0064a783  MOV EAX,dword ptr [EBP + 0x8]  ; the stack argument, the missile unit
    0064a786  TEST EAX,EAX
    0064a788  JZ 0x0064a79d                  ; a null unit answers 0 without reading
    0064a78a  CMP dword ptr [EAX],0x3        ; the unit type, exactly 3
    0064a78d  JNZ 0x0064a79d
    0064a78f  MOV EAX,dword ptr [EAX + 0x14] ; its missile data block
    0064a792  TEST EAX,EAX
    0064a794  JZ 0x0064a79d
    0064a796  MOV EAX,dword ptr [EAX + 0x2c] ; TargetY, the word missiles.md has at data +0x2c
    0064a799  POP EBP
    0064a79a  RET 0x4
    0064a79d  XOR EAX,EAX
    0064a79f  POP EBP
    0064a7a0  RET 0x4

(`Disasm 0064a780..0064a7c0`, 35 bytes, re-read on 2026-12-21; this function
writes nothing but EAX and cleans its one stack argument.) names.tsv gives it
`missile_target_y` and the same two gates, next to `FUN_0064a710`
(`missile_set_data_28`) and `FUN_0064a760` (`missile_set_data_2c`), which store
the +0x28 and +0x2c words. collision.md has its callers: `FUN_004d1bd0` seeds a
burst with it as the y coordinate, and `FUN_004d0060` reads the stored unit's
GUID from it; `missile-goal-step.md:36` splits the returned dword into the two
words it stands for.

A case builds a missile unit block and, when it has one, its data block, both
filled with a byte pattern so any write inside them shows, and calls the
function on the unit. The observables are EAX at the `RET`, ESP there (the
argument cleaned), ECX and EDX left as they came, EBX/ESI/EDI still zero, and
every byte of both blocks afterwards. A null unit is one case: that path reads
no memory, which matters because the emulator has no page at address 0.

`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. d2d reads this pair through `components/game/fight/`; the
port's own target-y read is not what this checks, only game.exe's answer.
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
FUNC = 0x64A780
TYPE = 3                          # the unit type this read accepts, CMP dword ptr [EAX],0x3
UNIT_SIZE = 0x40
DATA_SIZE = 0x60
UNIT_TYPE_OFF = 0x0               # the unit's type word
UNIT_DATA_OFF = 0x14              # the pointer to its missile data block
TARGET_Y = 0x2C                   # data + 0x2c, the dword this function answers
SIBLING_WORD = 0x28               # data + 0x28, the word FUN_0064a710 stores
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
ECX_IN, EDX_IN = 0xC0FFEE11, 0xD2D2BEEF     # values the function must leave alone
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts, less its words


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


UNIT_FILL = fill(UNIT_SIZE, 0x37)
DATA_FILL = fill(DATA_SIZE, 0xA5)


def pattern_dword(block, offset):
    """What the fill leaves at `offset` when nothing overwrites it."""
    return sum(block[offset + shift] << (8 * shift) for shift in range(4))


class Case:
    """One unit block: its type word, whether it has a data block, and what that
    block holds at +0x2c. `unit is None` is the null argument."""

    def __init__(self, kind=TYPE, has_data=True, value=0):
        self.kind = kind
        self.has_data = has_data
        self.value = value

    def __repr__(self):
        if self.kind is None:
            return "null"
        return f"type={self.kind:#x}, data={'yes' if self.has_data else 'no'}, y={self.value:#x}"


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
        """Build the unit (and its data block), call FUN_0064a780 on it and report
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
                machine.w32(data + TARGET_Y, case.value & MASK32)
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


def sign16(value):
    """What a MOVSX of the low word would leave in EAX."""
    word = value & 0xFFFF
    return (word - 0x10000) & MASK32 if word & 0x8000 else word


def type_passes(case, mutation):
    """Whether this function's type gate lets the case through under a model."""
    kind = case.kind
    if kind is None:
        return False
    if mutation == "type_gate_dropped":              # the compare would be dropped
        return True
    if mutation == "type_low_byte_only":             # CMP byte ptr [EAX],3 would pass 0x103
        return (kind & 0xFF) == TYPE
    if mutation == "type_neighbour_counts":          # type 2 and 4 read as missiles too
        return kind in (TYPE - 1, TYPE, TYPE + 1)
    return kind == TYPE


def answer_of(case, addresses, mutation):
    """The dword a model answers for a unit that passed both gates."""
    if mutation == "reads_plus_28":                  # the word FUN_0064a710 stores
        return pattern_dword(DATA_FILL, SIBLING_WORD)
    if mutation == "reads_the_unit":                 # the hop through +0x14 dropped
        return pattern_dword(UNIT_FILL, TARGET_Y)
    if mutation == "returns_the_data_pointer":
        return addresses.data
    if mutation == "sign_extended_word":             # a port keeping this as a short
        return sign16(case.value)
    if mutation == "low_word_only":
        return case.value & 0xFFFF
    return case.value


def model(case, addresses, mutation=None):
    """What FUN_0064a780 answers: the dword at data + 0x2c of a unit whose first
    dword is 3 and whose +0x14 points at that block; 0 for a failed gate."""
    if case.kind is None:                            # a null unit reads no memory
        answer = 1 if mutation == "null_unit_answers_one" else 0
    elif not type_passes(case, mutation):
        answer = 0
    elif not case.has_data:                            # a port reporting the missile answers 1
        answer = 1 if mutation == "no_data_answers_one" else 0
    else:
        answer = answer_of(case, addresses, mutation)

    unit = bytearray(UNIT_FILL)
    data = bytearray(DATA_FILL)
    if case.kind is not None:
        unit[UNIT_TYPE_OFF:UNIT_TYPE_OFF + 4] = (case.kind & MASK32).to_bytes(4, "little")
        following = addresses.data & MASK32
        unit[UNIT_DATA_OFF:UNIT_DATA_OFF + 4] = following.to_bytes(4, "little")
    if case.has_data and case.kind is not None:
        data[TARGET_Y:TARGET_Y + 4] = (case.value & MASK32).to_bytes(4, "little")

    return {
        "addresses": addresses,
        "eax": answer,
        "esp": SP_TOP + (4 if mutation == "ret_cleans_two_words" else 0),
        "ecx": ECX_IN,
        "edx": EDX_IN,
        "other_registers": (0, 0, 0),
        "unit": bytes(unit) if case.kind is not None else b"",
        "data": bytes(data) if case.has_data and case.kind is not None else b"",
    }


MUTATIONS = (
    "null_unit_answers_one", "type_gate_dropped", "type_low_byte_only", "type_neighbour_counts",
    "no_data_answers_one", "reads_plus_28", "reads_the_unit", "returns_the_data_pointer",
    "sign_extended_word", "low_word_only", "ret_cleans_two_words",
)

KEYS = ("eax", "esp", "ecx", "edx", "other_registers", "unit", "data")


def fixed_cases():
    """A null unit, each gate failing on its own way, the type read as a byte, the
    right shape with nothing stored at +0x2c, and dwords whose halves disagree so
    a short or a single word shows."""
    return (
        Case(kind=None),                                            # the null argument
        Case(kind=0, value=0x12345678),                             # type 0
        Case(kind=2, value=0x12345678),                             # type 2, one below
        Case(kind=4, value=0x12345678),                             # type 4, one above
        Case(kind=0x103, value=0x12345678),                         # the low byte is 3
        Case(has_data=False),                                       # a missile with no data block
        Case(value=0),                                              # nothing stored at +0x2c
        Case(value=0xFFFF),                                         # the high half is empty
        Case(value=0x12345678),
        Case(value=MASK32),                                         # the whole dword comes back
    )


def random_case(rng):
    kind = rng.choice((None, 0, 2, 3, 3, 3, 4, 0x103, rng.getrandbits(32)))
    has_data = rng.randrange(6) != 0
    value = rng.choice((0, 0xFFFF, 0x8000, MASK32, rng.getrandbits(32),
                        pattern_dword(DATA_FILL, SIBLING_WORD)))
    return Case(kind, has_data, value)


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} missile_target_y")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()