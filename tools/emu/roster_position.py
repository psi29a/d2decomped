# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster position getter FUN_0047a1b0 against a model written
from its disassembly.

Run: cd tools/emu && ./.venv/bin/python roster_position.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0047a1b0

    0047a1b0  PUSH EBP
    0047a1b1  MOV EBP,ESP
    0047a1b3  TEST ECX,ECX                  ; a null record writes zeros instead
    0047a1b5  JZ 0x0047a1c8
    0047a1b7  MOV EAX,dword ptr [ECX + 0x28]
    0047a1ba  MOV dword ptr [EDX],EAX       ; *out_x = the record's x
    0047a1bc  MOV ECX,dword ptr [ECX + 0x2c]
    0047a1bf  MOV EDX,dword ptr [EBP + 0x8]
    0047a1c2  MOV dword ptr [EDX],ECX       ; *out_y = the record's y
    0047a1c4  POP EBP
    0047a1c5  RET 0x4
    0047a1c8  MOV EAX,dword ptr [EBP + 0x8]
    0047a1cb  MOV dword ptr [EDX],0x0       ; a null record answers 0, 0
    0047a1d1  MOV dword ptr [EAX],0x0
    0047a1d7  POP EBP
    0047a1d8  RET 0x4

(`Disasm 0047A1B0..0047A290`, 256 bytes, read on 2026-12-21; the function ends at the
`RET 0x4` of 0x47a1d8 and 0x47a1e0 starts the next one.) ECX is a roster record, EDX a
pointer to write into and one stack word (popped by `RET 0x4`) a second pointer: the
record's +0x28 and +0x2c go to them, in that order, x first. A null record writes zero to
both and reads nothing. The two stores run in that order, so an out_x that aliases the
record's y field is written before the y field is read and both answers come back as x;
a case below does exactly that.

EAX holds the record's +0x28 on the field path, the value that load left in it, and the
stack word on the null path, which loads the second pointer into EAX before storing 0
through it. ECX ends up holding +0x2c on one path and stays zero on the other; EDX becomes
the stack word on one path and stays the out_x pointer on the other.

names.tsv:958 and party.md:451 describe this as the inverse of the setter `FUN_0047a100`,
which tools/emu/roster_small.py covers; party.md:451 gives its caller `FUN_0045ab60` and
`XrefsTo 0047a1b0` puts that one call at 0x45abac.

A case lays out a record block and an outputs block, both pattern-filled so every store
shows, points the two output pointers by place and offset (which may alias the record's own
fields) and calls. The observables are EAX, ECX and EDX at the `RET`, ESP there (one word
popped), EBP, EBX/ESI/EDI, EIP == emu.RET_MAGIC and every byte of both blocks.
`--mutation-check` plants one defect at a time in the model: `null_writes_nothing`,
`null_writes_a_one`, `x_and_y_swapped`, `reads_x_for_both`, `y_read_before_the_store`,
`stack_word_ignored`, `eax_keeps_a_callers_value`, `ret_pops_two_words` and
`frame_not_popped`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x47A1B0
X_OFF = 0x28                           # the record's x, read into EAX first
Y_OFF = 0x2C                           # the record's y, read after that store
RECORD_SIZE = 0x60                     # a roster record block, pattern-filled
OUTPUTS_SIZE = 0x40                    # where the two pointers may write

SEPARATE = "separate"                  # a word of the outputs block
RECORD_X = "record_x"                  # the record's own +0x28
RECORD_Y = "record_y"                  # the record's own +0x2c

MASK32 = 0xFFFFFFFF
INCOMING_EAX = 0x0DD4BEEF              # a caller's EAX
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Place:
    """One output pointer's target: a place and, for the outputs block, an offset."""

    def __init__(self, place=SEPARATE, offset=0):
        self.place = place
        self.offset = offset & (OUTPUTS_SIZE - 4)

    def address(self, record, outputs):
        """The address this pointer holds."""
        if self.place == RECORD_X:
            return record + X_OFF
        if self.place == RECORD_Y:
            return record + Y_OFF
        return outputs + self.offset

    def __repr__(self):
        return f"{self.place}+{self.offset:#x}"


class Case:
    """A roster record's two words, whether it is null, and where the pointers write."""

    def __init__(self, x=0, y=0, null=False, x_at=None, y_at=None):
        self.x = x & MASK32
        self.y = y & MASK32
        self.null = null
        self.x_at = x_at or Place(SEPARATE, 0)
        self.y_at = y_at or Place(SEPARATE, 4)

    def __repr__(self):
        return (f"record={'null' if self.null else (self.x, self.y)}, "
                f"x_at={self.x_at!r}, y_at={self.y_at!r}")


class Rig:
    """One emulator; the two blocks are refilled for every case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.record = self.machine.alloc(RECORD_SIZE + 16)
        self.outputs = self.machine.alloc(OUTPUTS_SIZE + 16)

    def run(self, case):
        """Fill both blocks, aim the two pointers and call FUN_0047a1b0."""
        machine = self.machine
        record = bytearray(fill(RECORD_SIZE, 0x5B))
        if not case.null:
            record[X_OFF:X_OFF + 4] = case.x.to_bytes(4, "little")
            record[Y_OFF:Y_OFF + 4] = case.y.to_bytes(4, "little")
        outputs = bytearray(fill(OUTPUTS_SIZE, 0xC3))
        machine.mu.mem_write(self.record, bytes(record))
        machine.mu.mem_write(self.outputs, bytes(outputs))

        returned = machine.call(FUNC, case.y_at.address(self.record, self.outputs),
                                ecx=0 if case.null else self.record,
                                edx=case.x_at.address(self.record, self.outputs),
                                regs={"eax": INCOMING_EAX}, limit=1000)
        read = machine.mu.reg_read
        return {
            "record": self.record,
            "outputs": self.outputs,
            "planted_record": bytes(record),
            "planted_outputs": bytes(outputs),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "record_after": bytes(machine.read(self.record, RECORD_SIZE)),
            "outputs_after": bytes(machine.read(self.outputs, OUTPUTS_SIZE)),
        }


def word_of(block, at):
    """The dword a block holds at an offset."""
    return int.from_bytes(bytes(block[at:at + 4]), "little")


def put_word(block, at, value):
    """One dword store into a block the model is rebuilding."""
    block[at:at + 4] = (value & MASK32).to_bytes(4, "little")


class Blocks:
    """The two blocks of a case by address, so a pointer that aims at either can be
    written through and read back the way game.exe does."""

    def __init__(self, record_address, outputs_address, record, outputs):
        self.record_base = record_address
        self.outputs_base = outputs_address
        self.blocks = {record_address: (RECORD_SIZE, record),
                       outputs_address: (OUTPUTS_SIZE, outputs)}

    def read(self, address):
        """The dword an address holds."""
        size, block = self.blocks[self.base_of(address)]
        return word_of(block, address - self.base_of(address))

    def write(self, address, value):
        """Store a dword at an address."""
        size, block = self.blocks[self.base_of(address)]
        put_word(block, address - self.base_of(address), value)

    def base_of(self, address):
        """Which of the two blocks an address belongs to; they do not overlap."""
        return (self.record_base if address < self.outputs_base else self.outputs_base)


def model(case, got, mutation=None):
    """What the getter does, in the order the code runs it: with a record, +0x28 to *out_x
    then +0x2c to *out_y; with a null record, zero to both and no read. The stores go
    through this model's own two blocks, so an aliasing pointer behaves as it does in
    game.exe: the store to *out_x lands before +0x2c is read."""
    record = bytearray(got["planted_record"])
    outputs = bytearray(got["planted_outputs"])
    blocks = Blocks(got["record"], got["outputs"], record, outputs)
    x_at = case.x_at.address(got["record"], got["outputs"])
    y_at = case.y_at.address(got["record"], got["outputs"])

    if case.null:
        # Nothing is read and both answers are zero; EAX holds the stack word the null path
        # loads at 0x47a1c8 to store through.
        if mutation != "null_writes_nothing":               # a port that writes nothing here
            written = (x_at,) if mutation == "stack_word_ignored" else (x_at, y_at)
            for address in written:
                blocks.write(address, 1 if mutation == "null_writes_a_one" else 0)
        expected = {"eax": y_at, "ecx": 0, "edx": x_at}
    elif mutation == "stores_y_first":                      # both read up front, y stored first
        blocks.write(y_at, case.y)
        blocks.write(x_at, case.x)
        expected = {"eax": case.y, "ecx": case.x, "edx": y_at}
    else:
        blocks.write(x_at, case.x)                          # *out_x = the record's x
        if mutation == "reads_x_for_both":                  # +0x28 read for both answers
            second = case.x
        elif mutation == "y_read_before_the_store":         # +0x2c read before that store
            second = case.y
        else:
            second = blocks.read(got["record"] + Y_OFF)     # what +0x2c holds by now
        through_x = mutation == "stack_word_ignored"        # both stores through out_x
        blocks.write(x_at if through_x else y_at, second)
        # The +0x28 load is what leaves that word in EAX; a port without it keeps its
        # caller's value there.
        first = INCOMING_EAX if mutation == "eax_keeps_a_callers_value" else case.x
        expected = {"eax": first, "ecx": second, "edx": y_at}

    return {
        "record_after": bytes(record),
        "outputs_after": bytes(outputs),
        **expected,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        # POP EBP puts the frame back and RET 0x4 cleans the one word. A port that dropped
        # the pop would leave EBP on the frame it built.
        "ebp": (SP_TOP - 12 if mutation == "frame_not_popped" else 0),
        "esp": SP_TOP + (-4 if mutation == "ret_pops_two_words" else 0),
        "eip": emu.RET_MAGIC,
    }


MUTATIONS = (
    "null_writes_nothing", "null_writes_a_one", "reads_x_for_both", "y_read_before_the_store",
    "stack_word_ignored", "stores_y_first", "eax_keeps_a_callers_value",
    "ret_pops_two_words", "frame_not_popped",
)

KEYS = ("record_after", "outputs_after", "eax", "ecx", "edx", "ebx", "esi", "edi",
        "ebp", "esp", "eip")


def fixed_cases():
    """Both blocks separate with two different answers, a null record over pattern-filled
    blocks, and the pointer that aliases the record's y field, which the store order shows.
    """
    return (
        Case(0x1111, 0x2222),
        Case(MASK32 - 7, 8, x_at=Place(SEPARATE, 8), y_at=Place(SEPARATE, 4)),
        Case(null=True),
        Case(null=True, x_at=Place(RECORD_Y), y_at=Place(SEPARATE, 0)),
        Case(0x1111, 0x2222, x_at=Place(RECORD_Y), y_at=Place(SEPARATE, 4)),
        Case(0x1111, 0x2222, x_at=Place(RECORD_X), y_at=Place(RECORD_Y)),
    )


def random_case(rng):
    """A record with two words and pointers that may land in either block."""
    places = [rng.choice((SEPARATE, SEPARATE, RECORD_X, RECORD_Y)) for _ in range(2)]
    x_at = Place(places[0], rng.randrange(0, OUTPUTS_SIZE // 4) * 4)
    y_at = Place(places[1], rng.randrange(0, OUTPUTS_SIZE // 4) * 4)
    return Case(rng.getrandbits(32), rng.getrandbits(32),
                null=rng.choice((False, False, True)), x_at=x_at, y_at=y_at)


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} roster_position")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()