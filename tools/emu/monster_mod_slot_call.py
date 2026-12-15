# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's monster-modifier slot call, FUN_004add90.

Run: cd tools/emu; .venv/bin/python -u monster_mod_slot_call.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004add90

collision.md:2811 reads this function and names the table it walks; names.tsv
rows 004ade40..004ade80 are its five callers (`monster_mod_dispatch_0..4`) and
`tools/emu/unit_client.py` runs those wrappers. This row adds the reading of the
dispatch itself from the disassembly and an oracle for it. Read from the
disassembly (163 bytes, 0x4add90..0x4ade34) and from the table dwords at
0x724e28. Run by `tools/emu/monster_mod_slot_call.py` (`--mutation-check`),
which fills that table with recorder stubs, seeds a monster unit and its data
block, and reads the ordered calls, the registers and the stack back after the
run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4add90 0x4ade40`.

Three stack arguments (unit, unit2 and slot), popped by the routine's `RET 0xc`. A null unit, a
unit whose first dword is not 1 or a null data block at unit `+0x14` returns at
once. The data block gives the flag `(byte[+0x16] >> 3) & 1` and the nine mod
ids at `+0x1c..+0x24`. For each id `m` the body reads the dword at
`0x724e28 + 4 * (slot + 5 * m)` and, when it is set, calls it with ECX the unit
(unit2 when the slot is 4), EDX the id `m` and the flag on the stack. The slot 4
branch computes the same address as `0x724e38 + 4 * (5 * m)` and passes unit2.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "type_gate_wrong",
    "data_gate_missing",
    "type_slot_wrong",
    "list_offset_wrong",
    "mod_count_eight",
    "mod_count_ten",
    "flag_bit_wrong",
    "flag_byte_offset_wrong",
    "flag_always_one",
    "flag_always_zero",
    "table_base_wrong",
    "index_stride_wrong",
    "index_slot_dropped",
    "slot4_unit_wrong",
    "slot4_base_wrong",
    "owner_every_slot",
    "mod_id_argument_wrong",
    "flag_argument_wrong",
    "null_entry_called",
    "answer_eax_zero",
    "ret_word_wrong",
    "ebx_not_restored",
    "esi_not_restored",
)

FUNC = 0x4ADD90
NAME = "monster_mod_slot_call"
TABLE = 0x724E28                              # the modifier table
SLOT4_TABLE = 0x724E38                        # the same table, four dwords on
STUB_BASE = 0x7F008000                        # one recorder per table index
STUB_STEP = 16
TABLE_SLOTS = 128                             # the indices the rig fills
UNIT_SIZE = 0x40
DATA_SIZE = 0x60
UNIT_TYPE = 0x0                               # the word that has to read 1
MONSTER_TYPE = 1
DATA_OFFSET = 0x14                            # the data block on the unit
FLAG_OFFSET = 0x16                            # the data byte carrying the flag
FLAG_ALT = 0x17                               # the byte beside it
FLAG_BIT = 0x3
LIST_OFFSET = 0x1C                            # the first mod id
ALT_LIST_OFFSET = 0x30                        # a second id list the rig writes
MOD_COUNT = 9
MOD_STRIDE = 5                                # the dwords between two slots
SLOT4 = 4                                     # the slot that passes unit2
CALLBACK_ANSWER = 0x41414141                  # what a recorder hands back
KEEP_EBX = 0x40000011
KEEP_ESI = 0x60000033
KEEP_EDI = 0x50000022
MASK = 0xFFFFFFFF
RET_WORDS = 3                                 # the three stack words RET 0xc pops
ENTRY_BYTES = 4
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 13 + 7) & 0xFF) for i in range(size))


class Case:
    """One dispatch: a unit, a second unit and a slot."""

    def __init__(self, machine, slot=0, mods=None, flag_byte=0x08,
                 unit_type=MONSTER_TYPE, no_data=False, nulls=()):
        if mods is None:
            mods = tuple(range(MOD_COUNT))
        self.slot = slot
        self.mods = tuple(list(mods) + [0x10] * MOD_COUNT)[:MOD_COUNT]
        self.alt = tuple((mod + 1) & 0xFF for mod in self.mods)
        self.flag_byte = flag_byte
        self.unit_type = unit_type
        self.unit_alt = 0
        self.no_data = no_data
        self.nulls = frozenset(nulls)
        self.unit = machine.alloc(UNIT_SIZE)
        self.unit2 = machine.alloc(UNIT_SIZE)
        self.data = 0 if no_data else machine.alloc(DATA_SIZE)

    def entry(self, index):
        """The table dword an index holds: a recorder stub, or nothing."""
        if index in self.nulls or index >= TABLE_SLOTS:
            return 0
        return STUB_BASE + STUB_STEP * index

    def arm(self, machine):
        """Write the unit, its data block and the table the dispatch walks."""
        machine.mu.mem_write(self.unit, pattern(UNIT_SIZE))
        unit = machine.view("unit", self.unit)
        unit.type = self.unit_type
        unit["class"] = self.unit_alt
        unit.data = self.data
        machine.mu.mem_write(self.unit2, pattern(UNIT_SIZE))
        if self.data:
            machine.mu.mem_write(self.data, pattern(DATA_SIZE))
            machine.mu.mem_write(self.data + FLAG_OFFSET, bytes([self.flag_byte & 0xFF]))
            machine.mu.mem_write(self.data + FLAG_ALT, bytes([self.flag_byte ^ 0x08]))
            for step, mod in enumerate(self.mods):
                machine.mu.mem_write(self.data + LIST_OFFSET + step, bytes([mod & 0xFF]))
            for step, mod in enumerate(self.alt):
                machine.mu.mem_write(self.data + ALT_LIST_OFFSET + step, bytes([mod & 0xFF]))
        for index in range(TABLE_SLOTS):
            machine.w32(TABLE + 4 * index, self.entry(index))

    def flag(self, claim=None):
        """The bit the data block reports."""
        if claim == "flag_always_one":
            return 1
        if claim == "flag_always_zero":
            return 0
        byte = self.flag_byte if claim != "flag_byte_offset_wrong" else self.flag_byte ^ 0x08
        bit = FLAG_BIT if claim != "flag_bit_wrong" else FLAG_BIT - 1
        return (byte >> bit) & 1

    def ids(self, claim=None):
        """The mod ids the data block lists."""
        ids = self.mods if claim != "list_offset_wrong" else self.alt
        count = MOD_COUNT
        if claim == "mod_count_eight":
            count = MOD_COUNT - 1
        elif claim == "mod_count_ten":
            count = MOD_COUNT + 1
        return (list(ids) + [0] * (count - MOD_COUNT))[:count]

    def address(self, mod, claim):
        """The table dword a step reads, with the reading a claim bends."""
        if self.slot == SLOT4:
            base = SLOT4_TABLE if claim != "slot4_base_wrong" else TABLE + 8
            return base + 4 * (mod * MOD_STRIDE)
        base = TABLE if claim != "table_base_wrong" else TABLE + 4
        stride = MOD_STRIDE if claim != "index_stride_wrong" else 4
        slot = 0 if claim == "index_slot_dropped" else self.slot
        return base + 4 * (mod * stride + slot)


def simulate(case, claim=None):
    """The calls a dispatch makes, in order, and the EAX it leaves."""
    gate = case.unit_alt if claim == "type_slot_wrong" else case.unit_type
    if gate != MONSTER_TYPE and claim != "type_gate_wrong":
        return [], 0
    if case.no_data and claim != "data_gate_missing":
        return [], 0
    flag = case.flag(claim)
    events = []
    answer = 0
    for mod in case.ids(claim):
        address = case.address(mod, claim)
        index = (address - TABLE) // 4
        answer = 0 if case.entry(index) == 0 else CALLBACK_ANSWER
        if case.entry(index) == 0 and claim != "null_entry_called":
            continue
        owner = case.unit
        second = case.slot == SLOT4 or claim == "owner_every_slot"
        if second and claim != "slot4_unit_wrong":
            owner = case.unit2
        pushed = 0 if claim == "flag_argument_wrong" else flag
        given = index if claim == "mod_id_argument_wrong" else mod
        events.append(("call", index, owner, given, pushed))
    if claim == "answer_eax_zero":
        answer = 0
    return events, answer


def entry_stack():
    """The ESP machine.call starts FUN_004add90 at: a return word and three words."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES * (1 + RET_WORDS)


class World:
    """The rig: one recorder per table index, each call logged with its arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        for index in range(TABLE_SLOTS):
            machine.hook(STUB_BASE + STUB_STEP * index,
                         lambda e, i=index: self.on_call(i, e), 1)

    def reset(self, case):
        self.events = []
        case.arm(self.machine)

    def on_call(self, index, machine):
        """A table handler: ECX the unit, EDX the mod id, the flag on the stack."""
        self.events.append(("call", index,
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0)))
        return CALLBACK_ANSWER


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real dispatch against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer = simulate(case, claim)
    diffs = []
    machine.call(FUNC, case.unit, case.unit2, case.slot, limit=CALL_LIMIT,
                 regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI})
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if not case.no_data and case.unit_type == MONSTER_TYPE:
        got = mu.reg_read(UC_X86_REG_EAX)
        if got != want_answer:
            diffs.append(f"EAX left at {got:#x}, the model wants {want_answer:#x}")
    for name, register, wanted in (("EBX", UC_X86_REG_EBX, KEEP_EBX),
                                   ("ESI", UC_X86_REG_ESI, KEEP_ESI),
                                   ("EDI", UC_X86_REG_EDI, KEEP_EDI)):
        got = mu.reg_read(register)
        if claim == name.lower() + "_not_restored":
            wanted = 0
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (ENTRY_BYTES if claim == "ret_word_wrong"
                                else ENTRY_BYTES * (1 + RET_WORDS))
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                              # slot 0, the nine ids in order
        Case(machine, slot=1, mods=(3, 1, 4, 1, 5, 9, 2, 6, 0)),     # ids out of order
        Case(machine, slot=4),                                       # the slot that passes unit2
        Case(machine, flag_byte=0x00),                               # the flag bit clear
        Case(machine, unit_type=0),                                  # not a monster
        Case(machine, no_data=True),                                 # a null data block
        Case(machine, slot=2, nulls=(2, 7, 12)),                     # empty table entries
        Case(machine, slot=3, mods=tuple(0x10 for _ in range(MOD_COUNT))),   # one id nine times
    ]


def random_cases(rng, machine, count):
    """Dispatches of other slots, id lists and flags."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          slot=rng.randrange(0, 9),
                          mods=tuple(rng.randrange(0, 12) for _ in range(MOD_COUNT)),
                          flag_byte=rng.choice((0x00, 0x08, 0x80, 0xFF)),
                          unit_type=rng.choice((1, 1, 1, 0, 2)),
                          no_data=rng.randrange(9) == 0,
                          nulls=tuple(rng.randrange(0, TABLE_SLOTS)
                                      for _ in range(rng.randrange(3)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"unit {case.unit:#x}, unit2 {case.unit2:#x}, data {case.data:#x}, "
            f"slot {case.slot}, type {case.unit_type}, ids {case.mods}")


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
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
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
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
