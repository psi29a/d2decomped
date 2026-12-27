# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's renderer thunk FUN_004f64e0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python renderer_cel_table.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f64e0

    004f64e0  PUSH EBP
    004f64e1  MOV EBP,ESP
    004f64e3  MOV EAX,dword ptr [EBP + 0x18]  ; argument 5, the gate
    004f64e6  TEST EAX,EAX
    004f64e8  JZ 0x004f650a                  ; no table for it: hand nothing to the driver
    004f64ea  MOV ECX,dword ptr [EBP + 0x1c] ; argument 6
    004f64ed  MOV EDX,dword ptr [EBP + 0x14] ; argument 4
    004f64f0  PUSH ECX                       ; pushed first, so it lands highest
    004f64f1  MOV ECX,dword ptr [EBP + 0x8]  ; argument 1, the driver's own pointer
    004f64f4  PUSH EAX                       ; argument 5
    004f64f5  MOV EAX,dword ptr [EBP + 0x10] ; argument 3
    004f64f8  PUSH EDX                       ; argument 4
    004f64f9  MOV EDX,dword ptr [EBP + 0xc]  ; argument 2
    004f64fc  PUSH EAX                       ; argument 3, so it lands at [ESP]
    004f64fd  MOV EAX,[0x007c8cc0]           ; the driver table, used without a test
    004f6502  MOV EAX,dword ptr [EAX + 0x8c] ; that slot's entry
    004f6508  CALL EAX                       ; ECX argument 1, EDX argument 2, four words behind it
    004f650a  POP EBP                        ; what the entry answers is EAX at the return
    004f650b  RET 0x18

(`Disasm 004F64E0..004F6600`, 44 bytes, read on 2026-12-21; the thunk ends at the `RET 0x18` of
0x4f650b and 0x4f6510 starts the next one.) A cdecl thunk over six stack arguments: argument 5
gates it, and with it zero nothing is passed to the driver. With it nonzero the driver's slot
`+0x8c` gets argument 1 in ECX, argument 2 in EDX and arguments 3, 4, 5 and 6 behind the return
address, argument 3 nearest; whatever the entry answers becomes this function's answer. Nothing
is written and EBP is the only register it saves.

The stack convention comes from the driver's own entry for that slot: `Disasm 005121A0..005122F0`
reads `[EBP + 0x8]` and up and ends `MOV ESP,EBP; POP EBP; RET 0x10` at 0x512245 to 0x512248, so
the entry removes its four words itself. That is what leaves the thunk's own six words for its
`RET 0x18`. The driver table at `DAT_007c8cc0` is dereferenced with no null test of its own.

names.tsv:1615 and video-drivers.md:204 name this `renderer_cel_table`, slot `+0x8c`, a cel
through a draw mode's table; `XrefsTo 004f64e0` lists six call sites in three functions, 0x497074
and 0x4970ce in `FUN_00496f80`, 0x4971e4 and 0x497212 in `FUN_00497110`, and 0x501f68 and
0x501f85 in `FUN_00501df0`.

A case lays out a fake driver table, pattern-filled with the four slots this reads named by it
each pointing at its own hooked block, plants that table at `DAT_007c8cc0` and calls the thunk
with six words. The observables are the log of which slot ran with which registers and words,
EAX at the end, ESP there, ECX/EDX, EBX/ESI/EDI/EBP back at what came in, EIP == emu.RET_MAGIC,
every byte of the table and the planted global itself. One case plants a null table with page 0
mapped and that slot's block written at 0x8c, so a thunk that tested for one is caught as well.
`--mutation-check` plants one defect at a time in the model: `gate_dropped`, `gate_inverted`,
`first_argument_wrong`, `second_argument_not_loaded`, `stack_arguments_shifted`,
`slot_neighbour_read`, `answer_not_forwarded`, `table_null_tested` and `frame_leaves_a_word`.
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
FUNC = 0x4F64E0
DRIVER_TABLE = 0x7C8CC0            # DAT_007c8cc0, the renderer's own slot table
SLOT = 0x8C                        # the entry this thunk calls
NEIGHBOUR_SLOTS = (0x84, 0x88, 0x90)   # its neighbours in the table, planted too so a wrong
                                      # offset answers a block of its own
ARGUMENTS = 6                      # RET 0x18: six words are this function's own
CALLEE_WORDS = 4                   # the entry removes them with its own RET 0x10
TABLE_SIZE = 0xC0
CALL_LIMIT = 2000

MASK32 = 0xFFFFFFFF
NULL_TABLE = 0                     # a table pointer of zero, used without a test
GATE_WORD = 3                      # argument 5: any word but zero passes it
INCOMING_ECX = 0xD2EDA5B           # nothing reads them; they only show where they were left
INCOMING_EDX = 0x4764E0F
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x5157EE0
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD
SLOT_ANSWERS = {0x84: 0xA1CE0001, 0x88: 0xB2CE0002, SLOT: 0xC3CE0003, 0x90: 0xD4CE0004}
# What each of the four blocks answers; the slot's own value is what a correct thunk returns.


def fill(size, step):
    """The bytes a table holds around its slots: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """Six words for the thunk and whether the driver table pointer is zero.
    """

    def __init__(self, args, null_table=False):
        self.args = tuple(word & MASK32 for word in args)
        self.null_table = null_table

    def __repr__(self):
        return "(" + ", ".join(f"{word:#x}" for word in self.args) + \
            (", null table" if self.null_table else "") + ")"


class Rig:
    """One emulator; the four table slots each point at their own hooked block."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        # A page of its own at 0 so a null table pointer still reads a slot out of it.
        self.machine.mu.mem_map(0x0, 0x1000, emu.UC_PROT_ALL)
        self.targets = {offset: self.machine.alloc(16) for offset in SLOT_ANSWERS}
        self.targets[0] = self.targets[SLOT]       # the word at 0x8c, read through a null table
        for offset, target in self.targets.items():
            if offset == 0:
                continue
            self.machine.hook(target, lambda current, slot=offset: self.on_slot(current, slot),
                              CALLEE_WORDS)
        self.machine.w32(0x8C, self.targets[SLOT])

    def on_slot(self, machine, offset):
        """Record which slot ran and what it was entered with."""
        read = machine.mu.reg_read
        taken = tuple(machine.r32(read(UC_X86_REG_ESP) + 4 + 4 * index)
                      for index in range(CALLEE_WORDS))
        self.calls += ((offset, read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), taken),)
        return SLOT_ANSWERS[offset]

    def run(self, case):
        """Lay out the table, plant the global and call FUN_004f64e0 with six words."""
        machine = self.machine
        table = machine.alloc(TABLE_SIZE + 16)
        machine.mu.mem_write(table, bytes(fill(TABLE_SIZE, 0x2A)))
        for offset, target in self.targets.items():
            if offset:
                machine.w32(table + offset, target)
        machine.w32(DRIVER_TABLE, NULL_TABLE if case.null_table else table)

        self.calls = ()
        table_before = bytes(machine.read(table, TABLE_SIZE))
        driver_before = machine.r32(DRIVER_TABLE)
        returned = machine.call(FUNC, *case.args, ecx=INCOMING_ECX, edx=INCOMING_EDX,
                                limit=CALL_LIMIT,
                                regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                      "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "table": table,
            "calls": self.calls,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "table_after": bytes(machine.read(table, TABLE_SIZE)),
            "driver_after": machine.r32(DRIVER_TABLE),
            "table_before": table_before,
            "driver_before": driver_before,
        }


# Removing its own six words leaves the stack exactly where it was found, so that is what a
# call ends with.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def forwarded(case, mutation=None):
    """Whether a case's gate lets the call through; a port that tested the driver pointer itself
    gives up on one that is null."""
    if case.null_table and mutation == "table_null_tested":
        return False
    gate = case.args[4] != 0
    if mutation == "gate_dropped":
        return True                               # a port that forwards for every caller
    if mutation == "gate_inverted":
        return not gate
    return gate


def model(case, got, mutation=None):
    """What it does: hand arguments 3 to 6 and the two in ECX and EDX to slot +0x8c when argument
    5 is not zero and return whatever that entry answered; nothing is written."""
    slot = NEIGHBOUR_SLOTS[-1] if mutation == "slot_neighbour_read" else SLOT
    gate = forwarded(case, mutation)
    if gate:
        first = case.args[3] if mutation == "first_argument_wrong" else case.args[0]
        second = INCOMING_EDX if mutation == "second_argument_not_loaded" else case.args[1]
        words = case.args[2:]
        if mutation == "stack_arguments_shifted":  # one word too few at the far end
            words = case.args[1:5]
        calls = ((slot, first, second, tuple(words)),)
        answer = SLOT_ANSWERS[slot]
    else:
        calls = ()
        first, second, answer = INCOMING_ECX, INCOMING_EDX, case.args[4]

    if mutation == "answer_not_forwarded":         # a port that answers 0 of its own accord
        answer = 0

    return {
        "calls": calls,
        "eax": answer,
        "ecx": first,
        "edx": second,
        "ebx": INCOMING_EBX,
        "esi": INCOMING_ESI,
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        # A port that leaves a word of the six behind is off by four here
        "esp": ENTRY_SP + (4 if mutation == "frame_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "table_after": got["table_before"],
        "driver_after": got["driver_before"],
    }


MUTATIONS = (
    "gate_dropped", "gate_inverted", "first_argument_wrong", "second_argument_not_loaded",
    "stack_arguments_shifted", "slot_neighbour_read", "answer_not_forwarded", "table_null_tested",
    "frame_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip",
        "table_after", "driver_after")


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


def fixed_cases():
    """Every argument a different word, the gate at zero and at its smallest nonzero value, the
    rest zero, a null table pointer and words that read as addresses or negative."""
    return (
        Case((0x11111111, 0x22222222, 0x33333333, 0x44444444, GATE_WORD, 0x66666666)),
        Case((0x11111111, 0x22222222, 0x33333333, 0x44444444, 0, 0x66666666)),
        Case((0xDEADBEEF, 0x1, 0x2, 0x3, 1, 0x4)),
        Case((MASK32, 0xFFFFFFFE, MASK32 - 1, 0x80000000, GATE_WORD, 0)),
        Case((0, 0, 0, 0, GATE_WORD, 0)),          # only the gate is not zero
        Case((0x7C8CC0, 0x5121A0, 0, 0, GATE_WORD, 0), null_table=True),
        Case((0x1, 0x2, 0x3, 0x4, MASK32, 0x5)),   # the gate read as negative
    )


def random_case(rng):
    args = tuple(rng.choice((0, 1, rng.getrandbits(32), MASK32, rng.randrange(0x10)))
                 for _ in range(ARGUMENTS))
    return Case(args, null_table=rng.choice((False, False, True)))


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
          f"renderer_cel_table")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()