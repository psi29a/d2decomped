# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster lookup FUN_0047a290 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python roster_name_by_alt_id.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0047a290

    0047a290  MOV EAX,dword ptr [0x007bb5c0]  ; the roster head
    0047a295  TEST EAX,EAX
    0047a297  JZ 0x0047a2b4                   ; an empty list answers 0
    0047a299  LEA ESP,[ESP]                   ; a no-op: the walk changes nothing else
    0047a2a0  CMP dword ptr [EAX + 0x3c],ECX  ; the first id of this record
    0047a2a3  JZ 0x0047a2b7
    0047a2a5  CMP dword ptr [EAX + 0x40],ECX  ; the second one
    0047a2a8  JZ 0x0047a2b7
    0047a2aa  MOV EAX,dword ptr [EAX + 0x80]  ; the next record
    0047a2b0  TEST EAX,EAX
    0047a2b2  JNZ 0x0047a2a0
    0047a2b4  XOR EAX,EAX
    0047a2b6  RET
    0047a2b7  ADD EAX,0x66                    ; the record's name
    0047a2ba  RET

(`Disasm 0047A290..0047A320`, 144 bytes, read on 2026-12-21; the function ends at the
`RET` of 0x47a2ba and 0x47a2c0 starts the next one.) Fastcall ECX an id: it walks the
roster linked list — head at DAT_007bb5c0, next at +0x80, as tools/emu/roster_small.py
describes — for the first record whose +0x3c or +0x40 equals that id, and answers that
record plus 0x66, the name inside it. Nothing matches, and an empty list, answer 0. There
is no test on the id itself, so 0 matches a record whose field is 0, and no visited set:
a record whose next points back at one before it walks forever, which the case below pins
with a fixed instruction limit. Nothing is written and no register but EAX changes.

names.tsv:962 and party.md:453 describe this lookup; its caller `FUN_00454f30` is at
game-calls.tsv:5267, and `XrefsTo 0047a290` puts that one call in it.

A case lays out a roster of records, each pattern-filled with two ids and a next pointer,
plants the head and calls with the id in ECX. The observables are EAX at the `RET`, ESP
there (a bare `RET`), ECX and the other incoming registers, EBP, EIP == emu.RET_MAGIC and
every byte of every record block, so a lookup that writes shows. A roster that never ends
stops on the instruction limit instead of returning, so its EAX is one of the records and
its EIP is wherever the budget ran out; those two are compared as such and its EIP is left
out. `--mutation-check` plants one defect at a time in the model: `second_id_ignored`,
`first_id_ignored`, `walk_stops_early`, `last_record_skipped`, `zero_id_matches_nothing`,
`name_not_added`, `name_offset_wrong`, `cycle_guarded` and `ret_pops_a_word`.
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
FUNC = 0x47A290
HEAD = 0x7BB5C0                      # DAT_007bb5c0, the roster head
FIRST_ID_OFF = 0x3C                  # the id compared first
SECOND_ID_OFF = 0x40                 # the one compared second
NAME_OFF = 0x66                      # what a match answers: record + 0x66
NEXT_OFF = 0x80                      # the next record
RECORD_SIZE = 0xC0                   # covers the name and the next pointer, pattern-filled

LIMIT = 400                          # a roster that never ends stops on this budget

MASK32 = 0xFFFFFFFF
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


class AnyOf:
    """A value that matches any of a set: a walk stopped by its instruction budget leaves
    EAX on one record and nothing in particular says which."""

    def __init__(self, values):
        self.values = tuple(values)

    def __eq__(self, other):
        return other in self.values

    def __repr__(self):
        return "any(" + ", ".join(f"{value:#x}" for value in self.values) + ")"


SKIP_EIP = object()                  # the instruction budget decides it; compared nowhere


def fill(size, step):
    """The bytes a record holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """A roster: the two ids of each of its records, and whether the last links back."""

    def __init__(self, ids=(), cycle=False):
        # One Case per roster: `()` above means an empty list, so an empty pair is a record
        # with no ids of its own rather than an argument.
        self.ids = tuple(ids) if isinstance(ids, tuple) else ()
        self.cycle = cycle

    def __repr__(self):
        return f"records={self.ids}, cycle={self.cycle}"


class Rig:
    """One emulator; every case plants its own records and head."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.records = ()

    def plant(self, case):
        """Lay out one record per pair of ids, linked in order, and plant the head."""
        machine = self.machine
        records = []
        for first, second in case.ids:
            block = machine.alloc(RECORD_SIZE + 16)
            machine.mu.mem_write(block, bytes(fill(RECORD_SIZE, 0x5B)))
            machine.w32(block + FIRST_ID_OFF, first & MASK32)
            machine.w32(block + SECOND_ID_OFF, second & MASK32)
            records.append(block)
        for index, block in enumerate(records):
            if case.cycle and index == len(records) - 1:
                machine.w32(block + NEXT_OFF, records[0])       # back to the head
            elif index + 1 < len(records):
                machine.w32(block + NEXT_OFF, records[index + 1])
            else:
                machine.w32(block + NEXT_OFF, 0)                # the end of an acyclic roster
        self.records = tuple(records)
        machine.w32(HEAD, records[0] if records else 0)

    def run(self, case, identifier):
        """Plant the roster and call FUN_0047a290 with the id in ECX."""
        machine = self.machine
        self.plant(case)
        head_before = machine.r32(HEAD)
        blocks_before = tuple(bytes(machine.read(block, RECORD_SIZE)) for block in self.records)
        returned = machine.call(FUNC, ecx=identifier & MASK32, limit=LIMIT)
        read = machine.mu.reg_read
        return {
            "records": self.records,
            "fields": tuple((first & MASK32, second & MASK32) for first, second in case.ids),
            "identifier": identifier & MASK32,
            "head": machine.r32(HEAD),
            "head_before": head_before,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "blocks": tuple(bytes(machine.read(block, RECORD_SIZE)) for block in self.records),
            "blocks_before": blocks_before,
        }


def model(case, got, mutation=None):
    """What the lookup does: the first record whose +0x3c or +0x40 is the id answers that
    record plus 0x66; nothing, an empty list and a walk that never ends answer nothing of
    their own."""
    identifier = got["identifier"]
    records = got["records"]
    match = -1
    for index, (first, second) in enumerate(got["fields"]):
        if mutation == "second_id_ignored":                # only +0x3c compared
            found = identifier == first
        elif mutation == "first_id_ignored":               # only +0x40 compared
            found = identifier == second
        elif mutation == "zero_id_matches_nothing" and identifier == 0:
            found = False                                  # a port that rejects the id 0
        else:
            found = identifier in (first, second)
        if found:
            match = index
            break
    if mutation == "walk_stops_early" and match > 0:       # a port that checks one record
        match = -1
    if mutation == "last_record_skipped" and match == len(got["fields"]) - 1:
        match = -1                                         # a port that stops one short

    # A roster that loops back and holds no match never ends on its own: the walk has no
    # visited set, so the run's instruction budget stops it with EAX on one of the records.
    left_on_a_record = bool(records) and case.cycle and match < 0
    if match >= 0:
        offset = NAME_OFF
        if mutation == "name_not_added":                   # the record itself answers
            offset = 0
        elif mutation == "name_offset_wrong":              # six bytes early
            offset = NAME_OFF - 6
        answer = {"eax": records[match] + offset, "eip": emu.RET_MAGIC}
    elif left_on_a_record:
        # A port that bounds the walk answers 0 instead of being stopped by the budget.
        if mutation == "cycle_guarded":
            answer = {"eax": 0, "eip": emu.RET_MAGIC}
        else:
            answer = {"eax": AnyOf(records), "eip": SKIP_EIP}
    else:
        answer = {"eax": 0, "eip": emu.RET_MAGIC}

    skip = () if answer["eip"] is not SKIP_EIP else ("eip",)
    popped = 4 if mutation == "ret_pops_a_word" else 0
    return {
        "head": got["head_before"],
        **answer,
        "ecx": identifier,
        "edx": 0,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": 0,
        # A bare RET leaves the harness's return word: nothing was pushed.
        "esp": SP_TOP + popped - (4 if left_on_a_record and answer["eip"] is SKIP_EIP else 0),
        "_skip": skip,
        "blocks": got["blocks_before"],                   # nothing writes a record
    }


MUTATIONS = (
    "second_id_ignored", "first_id_ignored", "walk_stops_early", "last_record_skipped",
    "zero_id_matches_nothing", "name_not_added", "name_offset_wrong", "cycle_guarded",
    "ret_pops_a_word",
)

KEYS = ("head", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "blocks")


def fixed_cases():
    """A match in the first, second and third record, a miss, an empty list, the id 0 found
    in a field, and a roster whose last record links back to its head."""
    return (
        Case(((0x1111, 0x2222),)),
        Case(((0x1111, 0x2222), (0x3333, 0x4444))),
        Case(((0x1111, 0x2222), (0x3333, 0x4444), (0x5555, 0x6666))),
        Case(((0, 0x4444),)),
        Case(),
        Case(((0x1111, 0x2222), (0x3333, 0x4444)), cycle=True),
    )


def identifiers():
    """The id each fixed case looks for: misses, then one field of a record."""
    return (
        0x1111,                                             # the first record's first id
        0x4444,                                             # the second record's second id
        0x6666,                                             # the third record's second id
        0,                                                  # an id a field can hold too
        0x51515151,                                         # a miss on an empty list
        0x9999,                                             # a miss on a roster that loops
    )


def random_case(rng):
    """A roster of up to four records, its last one sometimes linking back."""
    ids = tuple((rng.getrandbits(32), rng.getrandbits(32)) for _ in range(rng.randrange(0, 5)))
    return Case(ids, cycle=rng.choice((False, False, True)))


def random_identifier(rng, case):
    """An id that is one of the roster's fields or plainly absent."""
    if case.ids and rng.choice((True, False, False)):
        first, second = rng.choice(case.ids)
        return first if rng.choice((True, False)) else second
    return rng.getrandbits(32)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    pairs = list(zip(fixed_cases(), identifiers(), strict=True))
    while len(pairs) < count:
        case = random_case(rng)
        pairs.append((case, random_identifier(rng, case)))
    for number, (case, identifier) in enumerate(pairs):
        got = rig.run(case, identifier)
        want = model(case, got, mutation)
        skip = want.pop("_skip")
        for key in KEYS:
            if key in skip:
                continue
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} id={identifier:#x} "
                        f"{key}: got={got[key]!r} want={want[key]!r}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} roster_name_by_alt_id")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()