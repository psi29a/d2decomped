# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's necromancer pet clear, FUN_0056d840.

Run: cd tools/emu; .venv/bin/python -u necro_pet_clear.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0056d840

The pet tail of the summon do-functions, the call `FUN_0056d8d0` makes at
0x56d8f5 (pet-ai.md step 2, "record flags with bit 2 set"). ESI carries the
unit and EDI the game pointer; the prologue spills ECX and the epilogue puts
ESP back from EBP, so the run leaves the stack where it found it.

A null unit takes the internal error path at line 0xfa8. Otherwise
`FUN_00554070` (names.tsv's necro pet id getter, collision.md batch 29) reads
the id at unit[+0x14]+0x40 and `FUN_00552f60` looks the object up with the
game in ECX, type 1 in EDX and that id on the stack. A miss clears the id.

On a hit the bit at object +0xc8 bit 8 decides. Set, `FUN_00555600` frees the
object with the game in ECX, the object in EDX and that bit in EAX. Clear,
object +0xc4 takes the bit 0x4000000 and `FUN_0057ccb0` runs with the unit and
1 on the stack. Both paths end at `FUN_00554040` with the unit in ECX and -1
in EDX, which empties the id, and the value that call returns is the answer.

The rig hooks the five helpers and the three error entries, records the words
each is handed and reads the object's +0xc4 and +0xc8 back after the run.
Fixed cases cover a null unit, a miss, a hit with bit 8 clear, a hit with bit
8 set, a hit whose flag word carries bits 8 and 9, a hit with a flag word
whose bit 8 is clear and +0xcc set, and a hit with +0xc4 already 0xffffffff;
20 more are random. `--mutation-check` plants defects in the model and
requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x56D840
ASSERT_CALLER = 0x408090                        # hands back its call site
ASSERT_MSG = 0x408A60                           # the internal error report
FATAL_EXIT = 0x681E09                           # exit, never returns
PET_ID_GET = 0x554070                           # the necro pet id getter
OBJECT_FIND = 0x552F60                          # (game, type, id) lookup
OBJECT_FREE = 0x555600                          # (game, object) free
PET_ID_SET = 0x554040                           # the necro pet id setter
KILL = 0x57CCB0                                 # the kill helper
LINE = 0xFA8                                    # the null unit's line
ASSERT_TEXT = 0x6CC837                          # the report's text pointer
ASSERT_RESULT = 0xDEAD0056                      # what the hooked address call gives
FIND_TYPE = 1                                   # the object type looked up
FLAG_WORD = 0xC8                                # the object's flag dword
FLAG_SHIFT = 8                                  # the bit it tests
FLAG_OR = 0xC4                                  # the dword the kill path sets
FLAG_BIT = 0x4000000                            # the bit it sets there
EXTRA_WORD = 0xCC                               # the dword the bent shift reads
CLEAR = 0xFFFFFFFF                              # the value the id is cleared to
OBJECT_SIZE = 0x100                             # the bytes of an object record
UNIT_SIZE = 0x40                                # the bytes of a unit record
SET_RESULT = 0x5A5A0057                         # what the hooked setter gives back
ENTRY_EAX = 0x42430000                          # what the rig hands the entry
KEEP_EBX = 0x12345678                           # a register the run must keep
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised by the hooked exit so the null-unit path ends the call."""


class Case:
    """One clear: the unit, the game pointer, the id and the object found."""

    def __init__(self, machine, unit=True, found=True, flag=0x100, seed=0,
                 ident=0x2A, game=0x900000, extra=0):
        self.unit = machine.alloc(UNIT_SIZE) if unit else 0
        self.object = machine.alloc(OBJECT_SIZE) if found else 0
        self.flag = flag & 0xFFFFFFFF
        self.seed = seed & 0xFFFFFFFF
        self.extra = extra & 0xFFFFFFFF
        self.ident = ident & 0xFFFFFFFF
        self.game = game & 0xFFFFFFFF
        self.arm(machine)

    def arm(self, machine):
        """Put the object's three dwords back the way the clear starts from."""
        if self.object:
            machine.w32(self.object + FLAG_WORD, self.flag)
            machine.w32(self.object + FLAG_OR, self.seed)
            machine.w32(self.object + EXTRA_WORD, self.extra)


def entry_stack():
    """The ESP machine.call starts FUN_0056d840 at: a return word and no arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def abort(claim):
    """The error path's three events, and None for the value: the run does not return."""
    line = LINE + 1 if claim == "assert_line_wrong" else LINE
    text = ASSERT_TEXT + 4 if claim == "report_text_wrong" else ASSERT_TEXT
    address = ASSERT_RESULT + 4 if claim == "report_address_wrong" else ASSERT_RESULT
    events = [("line", line), ("report", text, address)]
    if claim == "error_path_returns":
        return events, 0
    code = 0 if claim == "exit_code_wrong" else CLEAR
    events.append(("exit", code))
    return events, None


def lookup(case, claim=None):
    """The getter and the lookup events, in the order the clear makes them."""
    events = []
    if claim != "get_call_dropped":
        owner = case.game if claim == "get_owner_wrong" else case.unit
        events.append(("get", owner))
    if claim != "find_call_dropped":
        game = case.unit if claim == "find_game_wrong" else case.game
        kind = FIND_TYPE + 1 if claim == "find_type_wrong" else FIND_TYPE
        ident = case.ident + 1 if claim == "find_id_wrong" else case.ident
        events.append(("find", game, kind, ident))
    return events


def bit_of(case, claim=None):
    """The bit the clear tests, read the way the model says it is read."""
    shift = 9 if claim == "flag_shift_wrong" else FLAG_SHIFT
    mask = 3 if claim == "flag_mask_wrong" else 1
    word = case.extra if claim == "flag_offset_wrong" else case.flag
    return (word >> shift) & mask


def tail(case, claim=None):
    """What follows the lookup: the free, or the flag store and the kill."""
    events = []
    store = False
    if case.object:
        bit = bit_of(case, claim)
        if bit and claim != "branch_inverted":
            if claim != "free_call_dropped":
                object_ = case.unit if claim == "free_edx_wrong" else case.object
                flag = 0 if claim == "free_eax_wrong" else bit
                events.append(("free", case.game, object_, flag))
        else:
            store = True
            if claim != "kill_call_dropped":
                unit = case.game if claim == "kill_arg_wrong" else case.unit
                mode = 0 if claim == "kill_mode_wrong" else 1
                events.append(("kill", unit, mode))
    if claim != "set_call_dropped":
        owner = case.game if claim == "set_owner_wrong" else case.unit
        value = 0 if claim == "set_value_wrong" else CLEAR
        events.append(("set", owner, value))
    return events, store


def words_after(case, claim=None):
    """The object's +0xc4 and +0xc8 after the run."""
    flag, word = case.flag, case.seed
    if tail(case, claim)[1] and claim != "flag_or_dropped":
        value = 0x8000000 if claim == "flag_or_value_wrong" else FLAG_BIT
        if claim == "flag_or_offset_wrong":
            flag |= value
        else:
            word |= value
    return word, flag


def model(case, claim=None):
    """The events game.exe should record and the value it should leave in EAX."""
    if case.unit == 0 and claim != "null_guard_dropped":
        return abort(claim)
    events = lookup(case, claim) + list(tail(case, claim)[0])
    return events, SET_RESULT if claim != "return_value_wrong" else SET_RESULT + 4


class World:
    """The rig: the five helpers and the three error entries, each recording."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(ASSERT_CALLER, self.on_line, 0)
        machine.hook(ASSERT_MSG, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(PET_ID_GET, self.on_get, 0)
        machine.hook(OBJECT_FIND, self.on_find, 1)
        machine.hook(OBJECT_FREE, self.on_free, 0)
        machine.hook(PET_ID_SET, self.on_set, 0)
        machine.hook(KILL, self.on_kill, 2)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_line(self, machine):
        self.events.append(("line", machine.arg(0)))
        return ASSERT_RESULT

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        self.events.append(("exit", machine.arg(0)))
        raise Fatal()

    def on_get(self, machine):
        self.events.append(("get", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.ident

    def on_find(self, machine):
        self.events.append(("find", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case.object

    def on_free(self, machine):
        self.events.append(("free", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.mu.reg_read(UC_X86_REG_EAX)))
        return 0

    def on_set(self, machine):
        self.events.append(("set", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return SET_RESULT

    def on_kill(self, machine):
        self.events.append(("kill", machine.arg(0), machine.arg(1)))
        return 0


def verify(machine, world, case, claim=None):
    """One real clear against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events, want = model(case, claim)
    word, flag = words_after(case, claim)
    left_want = sp + 8 if claim == "stack_words_wrong" else sp + 4
    ebp_want = 1 if claim == "ebp_not_restored" else 0
    aborted = False
    got = 0
    try:
        got = machine.call(ADDR, ecx=0x77, limit=CALL_LIMIT,
                           regs={"eax": ENTRY_EAX, "ebx": KEEP_EBX, "esi": case.unit,
                                 "edi": case.game})
    except Fatal:
        aborted = True
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    if (want is None) != aborted:
        diffs.append("the run aborted" if aborted else f"the run returned {got:#x}, the model aborts")
    if not aborted:
        if want is not None and got != want:
            diffs.append(f"EAX left at {got:#x}, the model wants {want:#x}")
        if case.object:
            for offset, wanted, label in ((FLAG_OR, word, "+0xc4"), (FLAG_WORD, flag, "+0xc8")):
                found = machine.r32(case.object + offset)
                if found != wanted:
                    diffs.append(f"object {label} is {found:#x}, the model wants {wanted:#x}")
        left = machine.mu.reg_read(UC_X86_REG_ESP)
        if left != left_want:
            diffs.append(f"ESP left at {left:#x}, the model wants {left_want:#x}")
        if machine.mu.reg_read(UC_X86_REG_EBP) != ebp_want:
            diffs.append(f"EBP is {machine.mu.reg_read(UC_X86_REG_EBP):#x}, "
                         f"the model wants {ebp_want:#x}")
        if machine.mu.reg_read(UC_X86_REG_EBX) != KEEP_EBX:
            diffs.append(f"EBX is {machine.mu.reg_read(UC_X86_REG_EBX):#x}, "
                         f"the model wants {KEEP_EBX:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "assert_line_wrong",
    "report_text_wrong",
    "report_address_wrong",
    "exit_code_wrong",
    "error_path_returns",
    "null_guard_dropped",
    "get_call_dropped",
    "get_owner_wrong",
    "find_call_dropped",
    "find_game_wrong",
    "find_type_wrong",
    "find_id_wrong",
    "free_call_dropped",
    "free_edx_wrong",
    "free_eax_wrong",
    "flag_shift_wrong",
    "flag_mask_wrong",
    "flag_offset_wrong",
    "branch_inverted",
    "flag_or_dropped",
    "flag_or_value_wrong",
    "flag_or_offset_wrong",
    "kill_call_dropped",
    "kill_arg_wrong",
    "kill_mode_wrong",
    "set_call_dropped",
    "set_owner_wrong",
    "set_value_wrong",
    "return_value_wrong",
    "stack_words_wrong",
    "ebp_not_restored",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, unit=False),                                  # the null unit
        Case(machine, found=False),                                 # a miss
        Case(machine, flag=0x100),                                  # bit 8 set: the free
        Case(machine, flag=0),                                      # bit 8 clear: the kill
        Case(machine, flag=0x300, seed=0xFFFFFFFF),                 # bits 8 and 9
        Case(machine, flag=0, extra=0x100, seed=0),                 # bit 8 clear, +0xcc set
        Case(machine, flag=0x100, seed=0xFFFFFFFF),
        Case(machine, flag=0x80, ident=0, game=0),
    ]


def random_cases(rng, machine, count):
    """Random clears: the unit, the object, its flag word and the id."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine, unit=rng.randrange(8) != 0, found=rng.randrange(4) != 0,
                          flag=rng.choice((0, 0x100, 0x300, rng.randrange(0x10000))),
                          seed=rng.choice((0, 0xFFFFFFFF, rng.randrange(0x10000))),
                          ident=rng.randrange(0x100), game=rng.choice((0, 0x900000)),
                          extra=rng.choice((0, 0x100))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"unit {case.unit:#x}, game {case.game:#x}, id {case.ident:#x}, "
            f"object {case.object:#x}, +0xc8 {case.flag:#x}, +0xc4 {case.seed:#x}")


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
    print(f"ok: {len(cases)} cases for FUN_0056d840 necro_pet_clear")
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
                raise SystemExit(f"UNCATCHED FUN_0056d840.{claim}")
            print(f"caught FUN_0056d840.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()