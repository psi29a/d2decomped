# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's monster skill sound lookup, FUN_004f4f40.

Run: cd tools/emu; .venv/bin/python -u monster_skill_sound.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004f4f40

The sound a monster plays for one of its skills, the call `FUN_004c9b40`
makes at 0x4c9c1b (the one call site XrefsTo shows) and unit-sounds.md reads
as "the matching MonSounds Skill1..4 for a monster". ECX carries the unit and
EDX the skill id, and the answer is clamped to zero.

The unit's dword at +4 is the class id (collision.md's MonStats lookup). It
has to be at least 0 and below the count at the block the pointer at 0x744304
names, +0xa80, or the answer is 0. The row sits at that block's +0xa78 base
plus the class id times 0x1a8, and a null row also answers 0.

The row's signed word at +0x14 goes to `FUN_00656f90`, names.tsv's
monsounds_row, and a null answer stops the run at 0. Then the eight signed
words at row +0x170 + 2*i, the monster's Skill1..Skill8 per objects.md, are
compared with the skill id. A match at slot 0..3 takes the dword at
monsounds +0x44 + 4*slot; a match beyond slot 3 is passed over. The answer is
EDX when it is not negative and 0 when it is.

The rig builds the game block, the rows and the monsounds row, hooks the
monsounds call and records the index it is handed, so the two bounds, the row
address, the index word, the eight skill words, the slot table and the clamp
are part of what the cases pin. Fixed cases cover a plain hit, two slots
matching, a match at slot 5, a negative sound, a class id of -1 and of the
count, an index word of 0xffff, a zero base with class id 0, a null unit, a
null monsounds row, a unit whose +0 differs from its +4, an index word whose
neighbour differs, a skill list shifted by one word and a hit with four
distinct sounds; 20 more are random. `--mutation-check` plants defects in the
model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4F4F40
MONSOUNDS_ROW = 0x656F90                        # names.tsv's monsounds_row
GAME_POINTER = 0x744304                         # the game data block pointer
GAME_BLOCK = 0xA88                              # the bytes of that block
TABLE_BASE = 0xA78                              # the MonStats table base
TABLE_COUNT = 0xA80                             # the MonStats row count
STRIDE = 0x1A8                                  # the bytes of a MonStats row
CLASS_ID = 0x4                                  # the unit's class id
INDEX_WORD = 0x14                               # the row's monsounds index
SKILL_WORD = 0x170                              # the row's Skill1..Skill8
SKILL_COUNT = 8                                 # the words compared
SOUND_SLOT = 0x44                               # the monsounds row's first skill sound
SOUND_ROW = 0x94                                # the bytes of a monsounds row
UNIT_SIZE = 0x20                                # the bytes of a unit record
ENTRY_EAX = 0x42430000                          # what the rig hands the entry
KEEP_EBX = 0x12345678                           # a register the run must restore
KEEP_EDI = 0x51525354                           # a register the run must restore
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


def word(value):
    """A signed word as the 16 bits game.exe stores."""
    return value & 0xFFFF


def sign(value):
    """The 16 bits game.exe reads back as a signed dword, from any signed input."""
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def write_word(machine, address, value):
    """Store a 16 bit word: the rig exposes a 16 bit read and a 32 bit write."""
    machine.mu.mem_write(address, struct.pack("<H", word(value)))


class Case:
    """One lookup: the unit, the table and the monsounds row behind it."""

    def __init__(self, machine, kind=1, head=3, index=2, skills=(0x11, 0, 0, 0, 0, 0, 0, 0),
                 sounds=(0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28), count=4,
                 skill=0x11, base=True, found=True, unit=True, index_next=0, other=None):
        self.unit = machine.alloc(UNIT_SIZE) if unit else 0
        self.count = count
        self.kind = kind
        self.head = head
        self.skill = skill & 0xFFFFFFFF
        self.base = machine.alloc(count * STRIDE) if base else 0
        self.rows = {}
        self.sound_values = tuple(sounds)
        self.game = machine.alloc(GAME_BLOCK)
        if base:
            for row in range(count):
                self.rows[self.base + row * STRIDE] = (index, index_next, tuple(skills),
                                                       tuple(skills[1:]) + (0,))
        self.sound_row = 0
        if found:
            self.sound_row = machine.alloc(SOUND_ROW)
        if unit:
            unit_view = machine.view("unit", self.unit)
            unit_view.type = head & 0xFFFFFFFF
            unit_view["class"] = kind & 0xFFFFFFFF
        self.arm(machine)

    def arm(self, machine):
        """Put the block, the rows and the monsounds row back the way the lookup starts."""
        machine.w32(self.game + TABLE_BASE, self.base)
        machine.w32(self.game + TABLE_COUNT, self.count)
        machine.w32(GAME_POINTER, self.game)
        for address, (index, index_next, skills, _shifted) in self.rows.items():
            write_word(machine, address + INDEX_WORD, index)
            write_word(machine, address + INDEX_WORD + 2, index_next)
            for slot, value in enumerate(skills):
                write_word(machine, address + SKILL_WORD + 2 * slot, value)
        if self.sound_row:
            for slot, value in enumerate(self.sound_values):
                machine.w32(self.sound_row + SOUND_SLOT + 4 * slot, value & 0xFFFFFFFF)


def entry_stack():
    """The ESP machine.call starts FUN_004f4f40 at: a return word and no arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def model(case, claim=None):
    """The events game.exe should record and the value it should leave in EAX."""
    events = []
    if case.unit == 0 and claim != "unit_null_gate_dropped":
        return events, 0
    ident = case.head if claim == "class_offset_wrong" else case.kind
    if ident < 0 and claim != "class_gate_signed":
        return events, 0
    count = case.count + 1 if claim == "class_gate_off_by_one" else case.count
    if ident >= count and claim != "class_gate_off_by_one":
        return events, 0
    stride = 0x1A4 if claim == "stride_wrong" else STRIDE
    row = case.base + ident * stride
    if row == 0 and claim != "null_row_gate_dropped":
        return events, 0
    fields = case.rows.get(row, (0, 0, (), ()))
    index = sign(fields[1] if claim == "index_offset_wrong" else fields[0])
    if claim == "index_sign_wrong":
        index &= 0xFFFF
    if claim == "monsounds_call_dropped":
        return events, 0
    events.append(("monsounds", index))
    if case.sound_row == 0:
        return events, 0
    skills = fields[3] if claim == "skill_offset_wrong" else fields[2]
    found = -1
    for slot in range(len(skills)):
        if skills[slot] != case.skill:
            continue
        if slot > 3 and claim != "match_beyond_four":
            continue
        if claim == "match_first_wins" and found >= 0:
            continue
        found = slot
    if found < 0:
        return events, 0
    slot = found + 1 if claim == "match_slot_offset_wrong" else found
    value = case.sound_values[slot] if slot < len(case.sound_values) else 0
    if claim == "clamp_dropped" or value >= 0:
        return events, value
    return events, 0


class World:
    """The rig: the monsounds row call, recording the index it is handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(MONSOUNDS_ROW, self.on_row, 1)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_row(self, machine):
        value = machine.arg(0)
        self.events.append(("monsounds", value - 0x100000000 if value & 0x80000000 else value))
        return self.case.sound_row


def verify(machine, world, case, claim=None):
    """One real lookup against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events, want = model(case, claim)
    got = machine.call(ADDR, ecx=case.unit, edx=case.skill, limit=CALL_LIMIT,
                       regs={"eax": ENTRY_EAX, "ebx": KEEP_EBX, "esi": KEEP_ESI,
                             "edi": KEEP_EDI})
    left_want = sp + 8 if claim == "stack_words_wrong" else sp + 4
    answer = want + 1 if claim == "return_value_wrong" else want
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    if got != answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != left_want:
        diffs.append(f"ESP left at {left:#x}, the model wants {left_want:#x}")
    for register, wanted in ((UC_X86_REG_EBX, KEEP_EBX), (UC_X86_REG_EDI, KEEP_EDI),
                             (UC_X86_REG_ESI, KEEP_ESI)):
        moved = wanted + 1 if claim == {UC_X86_REG_EBX: "ebx_not_restored",
                                        UC_X86_REG_EDI: "edi_not_restored",
                                        UC_X86_REG_ESI: "esi_not_restored"}[register] else wanted
        if machine.mu.reg_read(register) != moved:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {moved:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "unit_null_gate_dropped",
    "class_offset_wrong",
    "class_gate_signed",
    "class_gate_off_by_one",
    "stride_wrong",
    "null_row_gate_dropped",
    "index_offset_wrong",
    "index_sign_wrong",
    "monsounds_call_dropped",
    "skill_offset_wrong",
    "match_first_wins",
    "match_beyond_four",
    "match_slot_offset_wrong",
    "clamp_dropped",
    "return_value_wrong",
    "ebx_not_restored",
    "edi_not_restored",
    "esi_not_restored",
    "stack_words_wrong",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                 # a plain hit on slot 0
        Case(machine, skills=(0x11, 0x11, 0, 0, 0, 0, 0, 0)),          # two slots match
        Case(machine, skills=(0, 0, 0, 0, 0, 0x11, 0, 0)),             # a match at slot 5
        Case(machine, sounds=(-1, 0x22, 0x23, 0x24)),                  # a negative sound
        Case(machine, kind=-1),                                        # a negative class id
        Case(machine, kind=4),                                         # the class id at the count
        Case(machine, index=-1),                                       # an index word of 0xffff
        Case(machine, kind=0, base=False),                             # a null row
        Case(machine, unit=False),                                     # a null unit
        Case(machine, found=False),                                    # a null monsounds row
        Case(machine, head=3, kind=0),                                 # +0 differs from +4
        Case(machine, index=2, index_next=7),                          # the index neighbour
        Case(machine, skills=(0, 0x11, 0, 0, 0, 0, 0, 0)),             # the list shifted
        Case(machine, kind=3, sounds=(0x31, 0x32, 0x33, 0x34)),
    ]


def random_cases(rng, machine, count):
    """Random lookups: the class id, the skill words, the index and the sounds."""
    cases = []
    for _ in range(count):
        kind = rng.choice((-1, 0, 1, 2, 3, 4, 9))
        cases.append(Case(machine, kind=kind,
                          head=rng.randrange(4), index=rng.choice((0, 1, 2, -1, 300)),
                          skill=rng.choice((0x11, 0x11, 0x12, 0x99, -1)),
                          skills=tuple(rng.choice((0, 0x11, 0x11, 0x12, 0x13)) for _ in range(8)),
                          sounds=tuple(rng.choice((0, 0x21, -1, 0x7FFFFFFF)) for _ in range(8)),
                          base=not (rng.randrange(8) == 0 and kind == 0),
                          found=rng.randrange(8) != 0,
                          unit=rng.randrange(16) != 0))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    row = case.rows.get(case.base + case.kind * STRIDE)
    return (f"unit {case.unit:#x}, +4 {case.kind:#x}, +0 {case.head:#x}, skill {case.skill:#x}, "
            f"row {row}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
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
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_004f4f40 monster_skill_sound")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_004f4f40.{claim}")
            print(f"caught FUN_004f4f40.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()