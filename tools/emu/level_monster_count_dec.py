# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's level count decrement FUN_00547e90 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python level_monster_count_dec.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00547e90

    00547e90  PUSH ESI
    00547e91  MOV ESI,EDX                     ; the unit
    00547e93  PUSH EDI
    00547e94  MOV EDI,ECX                     ; the base of an array of record pointers
    00547e96  MOV EDX,0x2                     ; the bit this one asks about
    00547e9b  MOV ECX,ESI
    00547e9d  CALL 0x00573540                 ; that bit already set? then nothing to do
    00547ea2  TEST EAX,EAX
    00547ea4  JNZ 0x00547ec1
    00547ea6  MOV ECX,ESI
    00547ea8  CALL 0x00573520                 ; otherwise the slot this unit counts in
    00547ead  MOV EDI,dword ptr [EDI + EAX*0x4]
    00547eb0  PUSH ESI
    00547eb1  CALL 0x006259b0                 ; the unit on the stack; nonzero, nothing to do
    00547eb6  TEST EAX,EAX
    00547eb8  JNZ 0x00547ec1
    00547eba  ADD dword ptr [EDI + 0x2d0],-0x1
    00547ec1  POP EDI
    00547ec2  POP ESI
    00547ec3  RET

(`Disasm 00547E90..00547F30`, 160 bytes, read on 2026-12-21; this entry ends at the `RET` of
0x547ec3 and the next starts at 0x547ed0.) Fastcall: ECX an array of record pointers, EDX a unit.
Nothing happens when `FUN_00573540` answers nonzero for it, which is that unit's `[unit + 0x14]`
record already carrying bit 1 of its `+0x5c` word; otherwise the slot comes from `FUN_00573520`,
whose answer is `[that record + 0x58]`, and the array element at `slot * 4` is the record whose
`+0x2d0` loses one — unless `FUN_006259b0`, given the unit on the stack, answers nonzero. Only ESI
and EDI are saved and a plain `ret` ends it, so EDX still carries the mask 2.

Both level helpers read the same three guards (`Disasm 00573520..00573560`): a null unit answers 0
and leaves ECX alone, a unit whose word at +0 is not 1 does the same, and so does one with no `+0x14`
record — after which EAX is 0 while **ECX holds that record**, since both load `[unit + 0x14]` before
testing it. That leftover is what reaches `FUN_006259b0`, and `XrefsTo 00547e90` gives one site, in
`FUN_005cc960` at 0x5cc9d0: ECX `[EDI + 0xf0]`, EDX the unit (`Disasm 005CC980..005CCA00`).

The oracle lays out one block holding the array, a unit, its record and eight records of their own,
each with distinct words at `+0x2cc`, `+0x2d0` and `+0x2d4` so a wrong slot or offset shows in the
bytes. `FUN_006259b0` is hooked (one stack word) to answer what each case says; the two level helpers
run as game.exe's own against that block. Its answer is what EAX holds on the way out. The
observables are the whole block before and after, the ordered log of the hooked call with its
argument and ECX,EAX, ECX (that leftover), EDX, EBX/ESI/EDI/EBP/ESP/EIP. `--mutation-check` plants one defect at a time in the model:
`guard_ignored`, `slot_always_first`, `slot_off_by_one`, `slot_word_at_0x5c`, `decrement_at_0x2cc`,
`decrement_at_0x2d4`, `incremented_instead`, `pet_answer_ignored`, `pet_answer_inverted`,
`leftover_is_the_unit`, `amount_word_zeroed`, `esi_not_restored` and `stack_imbalanced`.

A null ECX base would read address `slot * 4`, which is out of this block, so every case gives it a
base; each case's slot is inside the array.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x547E90
BIT_HELPER = 0x573540            # (ECX a unit, EDX a mask); answers 1 when that record has the bit
SLOT_HELPER = 0x573520           # (ECX a unit); answers [its record + 0x58], else 0
PET_CHECK = 0x6259B0             # one stack word, a unit; hooked here so its answer can be chosen
UNIT_WORD_OFF = 0x0              # the guard: this word must be 1
RECORD_PTR_OFF = 0x14            # the unit's record
SLOT_WORD_OFF = 0x58             # the slot, in that record
BIT_WORD_OFF = 0x5C              # and the flags it carries
MASK_BIT = 2                     # the bit FUN_00547e90 asks about
COUNT_FIELD_OFF = 0x2D0          # the word that loses one
BELOW_NEIGHBOUR_OFF = 0x2CC
ABOVE_NEIGHBOUR_OFF = 0x2D4

SLOTS = 8                        # entries in the array, each to a record of its own
RECORD_SIZE = 0x300
UNIT_SIZE = 0x80
BASE_OFF = 0
UNIT_OFF = 64
UNIT_RECORD_OFF = UNIT_OFF + UNIT_SIZE            # the unit's own record sits inside the block
RECORDS_OFF = UNIT_RECORD_OFF + UNIT_SIZE
WORLD_SIZE = RECORDS_OFF + SLOTS * RECORD_SIZE

MASK32 = 0xFFFFFFFF
COUNT_START = 0x2000             # each record's count starts somewhere of its own
BELOW_WORD = 0xCAFEF00D
ABOVE_WORD = 0xFACEFEED
# Registers a caller leaves behind. This function saves ESI and EDI and restores both.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x547E90A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


def fill(size, step):
    """The bytes the block holds before anything is planted: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """What the unit and its record look like, and what the hooked check answers."""

    def __init__(self, kind=1, has_record=True, slot=2, bits=MASK_BIT | 0x10, pet_answer=0,
                 null_unit=False):
        self.kind = kind & MASK32
        self.has_record = has_record and not null_unit
        self.slot = slot % SLOTS
        self.bits = bits & 0xFFFF
        self.pet_answer = pet_answer & MASK32
        self.null_unit = null_unit

    def __repr__(self):
        return (f"kind={self.kind:#x} record={self.has_record} slot={self.slot} "
                f"bits={self.bits:#x} pet={self.pet_answer:#x} null={self.null_unit}")


class Rig:
    """One emulator; the two level helpers are game.exe's own and the unit check is hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.checks = ()
        self.answer = 0                  # what the hook answers for the case being run
        # The unit goes on the stack, so the stub takes that one word.
        self.machine.hook(PET_CHECK, lambda current: self.on_check(current), 1)

    def on_check(self, machine):
        self.checks += (("check", machine.arg(0), machine.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answer

    def run(self, case):
        """Lay out the block and call FUN_00547e90 over it."""
        machine = self.machine
        world = machine.alloc(WORLD_SIZE + 16)
        machine.mu.mem_write(world, image(case, world))
        before = bytes(machine.read(world, WORLD_SIZE))
        unit = world + UNIT_OFF

        self.checks = ()
        self.answer = case.pet_answer
        eax = machine.call(FUNC, ecx=world + BASE_OFF, edx=0 if case.null_unit else unit, limit=1000,
                           regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                 "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "world": world,
            "before": before,
            "checks": self.checks,
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "world_after": bytes(machine.read(world, WORLD_SIZE)),
        }


# No stack words at all: a plain ret leaves the stack where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def image(case, world):
    """The bytes of the block before the call: pattern, then the array and the planted words."""
    data = bytearray(fill(WORLD_SIZE, 0x2A))
    for slot in range(SLOTS):                        # every entry points at a record of its own
        put(data, BASE_OFF + slot * 4, (world + RECORDS_OFF + slot * RECORD_SIZE) & MASK32)
    record = world + UNIT_RECORD_OFF if case.has_record else 0
    put(data, UNIT_OFF + UNIT_WORD_OFF, case.kind)
    put(data, UNIT_OFF + RECORD_PTR_OFF, record)
    if case.has_record:
        at = record - world
        put(data, at + SLOT_WORD_OFF, case.slot)
        put(data, at + BIT_WORD_OFF, case.bits)
    for slot in range(SLOTS):                        # and each record keeps its own count
        at = RECORDS_OFF + slot * RECORD_SIZE        # an offset in the block, not an address
        put(data, at + BELOW_NEIGHBOUR_OFF, BELOW_WORD)
        put(data, at + COUNT_FIELD_OFF, COUNT_START + slot)
        put(data, at + ABOVE_NEIGHBOUR_OFF, ABOVE_WORD)
    return bytes(data)


def put(data, offset, word):
    data[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")


def plan_for(case, mutation=None):
    """The slot the array is read at and whether that bit stops it, with one defect bent."""
    reads_a_slot = not case.null_unit and case.kind == 1 and case.has_record
    if not reads_a_slot:
        slot = 0                                    # both helpers answer 0 without a slot
    elif mutation == "slot_word_at_0x5c":           # one that reads the flags word as a slot
        slot = case.bits & MASK32 % SLOTS
    elif mutation == "slot_always_first":
        slot = 0
    elif mutation == "slot_off_by_one":
        slot = (case.slot + 1) % SLOTS
    else:
        slot = case.slot
    guarded = reads_a_slot and (case.bits & MASK_BIT) != 0
    if mutation == "guard_ignored":                 # one that never looks at it
        guarded = False
    return {"slot": slot % SLOTS, "guarded": guarded}


def model(case, got, mutation=None):
    """What it does: nothing when that bit is already set; otherwise the unit check's answer decides
    whether the chosen record's count loses one. ESI and EDI go back, ECX keeps what the slot helper
    left there and EDX still holds the mask."""
    world = got["world"]
    unit = world + UNIT_OFF
    plan = plan_for(case, mutation)

    checks = (()) if plan["guarded"] else (
        ("check", 0 if case.null_unit else unit, leftover(world, case)),)

    decremented = not plan["guarded"] and case.pet_answer == 0
    if mutation == "pet_answer_ignored":             # one that never reads the check's answer
        decremented = not plan["guarded"]
    elif mutation == "pet_answer_inverted":          # and one that reads it backwards
        decremented = not plan["guarded"] and case.pet_answer != 0

    data = bytearray(got["before"])
    if decremented:
        offset = {"decrement_at_0x2cc": BELOW_NEIGHBOUR_OFF,
                  "decrement_at_0x2d4": ABOVE_NEIGHBOUR_OFF}.get(mutation, COUNT_FIELD_OFF)
        at = RECORDS_OFF + plan["slot"] * RECORD_SIZE + offset
        old = int.from_bytes(data[at:at + 4], "little")
        put(data, at, (old + (1 if mutation == "incremented_instead" else -1)) & MASK32)

    # On a case that stops at the bit, EAX is that helper's own answer of 1; past it, the hook's.
    return {
        "checks": checks,
        "eax": 1 if plan["guarded"] else case.pet_answer,
        "ecx": leftover(world, case, mutation),
        "edx": 0 if mutation == "amount_word_zeroed" else MASK_BIT,
        "ebx": INCOMING_EBX,
        "esi": INCOMING_ESI if mutation != "esi_not_restored" else (UNIT_OFF & MASK32),
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (8 if mutation == "stack_imbalanced" else 0),
        "eip": emu.RET_MAGIC,
        "world_after": bytes(data),
    }


def leftover(world, case, mutation=None):
    """The address ECX holds afterwards: the unit's record, which is what both helpers leave there
    once a unit whose word at +0 is 1 gets that far, and the unit itself otherwise."""
    if case.null_unit:
        answer = 0
    elif case.kind != 1:
        answer = world + UNIT_OFF                      # the word test failed before the load
    else:
        answer = (world + UNIT_RECORD_OFF) if case.has_record else 0
    if mutation == "leftover_is_the_unit" and not case.null_unit:
        answer = world + UNIT_OFF
    return answer


MUTATIONS = (
    "guard_ignored", "slot_always_first", "slot_off_by_one", "slot_word_at_0x5c",
    "decrement_at_0x2cc", "decrement_at_0x2d4", "incremented_instead", "pet_answer_ignored",
    "pet_answer_inverted", "leftover_is_the_unit", "amount_word_zeroed", "esi_not_restored",
    "stack_imbalanced",
)

KEYS = ("checks", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "world_after")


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
                        f"got={_short(got[key])} want={_short(want[key])}")
    return None


def _short(value):
    """A value's ends, so a block difference still reads on one line."""
    if isinstance(value, (bytes, bytearray)):
        head, tail = bytes(value[:8]).hex(), bytes(value[-8:]).hex()
        return f"<{len(value)} bytes {head}...{tail}>"
    return repr(value)


def fixed_cases():
    """The count going down, each guard that stops it, and slots other than the first."""
    return (
        Case(),                                       # kind 1, a record without that bit: counts down
        Case(slot=0),                                 # the first slot, which two mutants pick
        Case(slot=7),                                 # and the last
        Case(bits=MASK_BIT),                          # the bit already set: nothing happens
        Case(bits=0),                                 # no flags at all in that record
        Case(kind=0),                                 # a unit whose word at +0 is not 1
        Case(kind=2),
        Case(has_record=False),                       # and one with no record of its own
        Case(pet_answer=1, bits=0),                   # the unit check answering nonzero; without the
        Case(pet_answer=MASK32, bits=0x10),           # bit above, so it is reached at all
        Case(null_unit=True),                         # no unit at all
    )


def random_case(rng):
    return Case(
        kind=rng.choice((1, 1, 0, 2, MASK32)),
        has_record=rng.random() < 0.8,
        slot=rng.randrange(SLOTS),
        bits=rng.choice((0, MASK_BIT, MASK_BIT | 0x10, rng.getrandbits(16))),
        pet_answer=rng.choice((0, 0, 1, 2, MASK32)),
        null_unit=rng.random() < 0.15,
    )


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} "
          f"level_monster_count_dec")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
