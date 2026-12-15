#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c1c90: free a located item from a unit.

    cd tools/emu && .venv/bin/python client_item_free.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x4c1c90 0x4c1d60`, 2026-12-15) is: **ESI** the unit, one
stack argument the item record (type 4 at `+0`, its id at `+0xc`), **ECX** whatever the
caller left. `FUN_00627d40` (items-common-trace.md, "valid-item getter for byte D +0x44",
the worn spot) runs on the record; a 4 or 5 means a hand, and then `FUN_0063d2b0`,
`FUN_00623d60`, `FUN_0046f280` (gfx_layer_flags_clear) and `FUN_0063e490`
(inv_slot_item_by_mode, handed the address of the argument slot) run. The inventory head
at `[unit+0x60]` and the record go to `FUN_0063ad90`, which takes the item out of a grid
(detach-item-from-container.md); a null result ends the body. Otherwise, when `[unit]` is
0 the head goes to `FUN_0063bef0` and its result is dropped, the head candidate and 0x100,
0x96 and the string at 0x6dab78 go to `FUN_006280a0`, a null result there releases the
item's stats through `FUN_006277f0`, and `FUN_0063be30` takes the head and the worn spot.
The tail hands `FUN_00465ee0` (unit_remove_table_a) the record's id and type, or -1 and 6
when the record is null, and returns whatever it returns. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4c1c90 0x4c1d60 /tmp/d.txt

# gaps-runs: 004c1c90
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "item_data_call_dropped",
    "item_data_arg_wrong",
    "worn_values_wrong",
    "worn_second_dropped",
    "worn_test_dropped",
    "worn_test_inverted",
    "hand_item_call_dropped",
    "hand_item_args_swapped",
    "hand_slot_call_dropped",
    "hand_slot_args_wrong",
    "layer_clear_call_dropped",
    "layer_clear_unit_wrong",
    "layer_clear_byte_wrong",
    "inv_slot_call_dropped",
    "inv_slot_args_swapped",
    "inv_slot_address_wrong",
    "inv_slot_worn_wrong",
    "grid_remove_call_dropped",
    "grid_remove_args_swapped",
    "grid_null_test_dropped",
    "unit_type_test_dropped",
    "reload_call_dropped",
    "reload_arg_wrong",
    "reload_result_used",
    "check_call_dropped",
    "check_args_wrong",
    "check_zero_test_dropped",
    "release_call_dropped",
    "release_args_swapped",
    "slot_call_dropped",
    "slot_args_swapped",
    "table_remove_call_dropped",
    "table_id_wrong",
    "table_type_wrong",
    "null_record_id_wrong",
    "null_record_type_wrong",
    "null_record_test_dropped",
    "ret_word_wrong",
)

FUNC = 0x4C1C90
NAME = "client_item_free"
ITEM_DATA = 0x627D40                                    # FUN_00627d40, item_data_byte44
HAND_ITEM = 0x63D2B0                                    # FUN_0063d2b0
HAND_SLOT = 0x623D60                                    # FUN_00623d60
LAYER_CLEAR = 0x46F280                                  # FUN_0046f280, gfx_layer_flags_clear
INV_SLOT = 0x63E490                                     # FUN_0063e490, inv_slot_item_by_mode
GRID_REMOVE = 0x63AD90                                  # FUN_0063ad90, the item out of a grid
RELOAD = 0x63BEF0                                       # FUN_0063bef0
CHECK = 0x6280A0                                        # FUN_006280a0
RELEASE = 0x6277F0                                      # FUN_006277f0, the stats off the owner
SLOT_NOTE = 0x63BE30                                    # FUN_0063be30
TABLE_REMOVE = 0x465EE0                                 # FUN_00465ee0, unit_remove_table_a
UNIT_SIZE = 0x100
UNIT_TYPE = 0x0                                         # the word tested against 0
UNIT_INVENTORY = 0x60                                   # the inventory head
ITEM_SIZE = 0x40
ITEM_TYPE = 0x0                                         # 4 for an item
ITEM_ID = 0xC
HAND_SPOTS = (4, 5)                                     # the two hands
CHECK_FLAG = 0x100
CHECK_CODE = 0x96
TEXT_AT = 0x6DAB78
NULL_ID = 0xFFFFFFFF
NULL_TYPE = 6
RETURNED = 0x5A5A5A5A                                   # what the table remove hands back
ARG_BYTES = 4                                           # the one stack argument
ENTRY_BYTES = 4 + ARG_BYTES                             # the return word and the argument
SLOT_SHIFT = 4                                          # the argument slot sits above the return word
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Case:
    """One call: the unit, the item record and the answer each callee gives."""

    def __init__(self, machine, unit_word=1, inventory=0x33333333, item_type=4, item_id=0x1234,
                 worn=4, hand_byte=2, found=0x44444444, reloaded=0x66666666, checked=0,
                 record=True, ecx_in=0x11111111):
        self.unit_word = unit_word
        self.inventory = inventory
        self.item_type = item_type
        self.item_id = item_id
        self.worn = worn
        self.hand_byte = hand_byte
        self.found = found
        self.reloaded = reloaded
        self.checked = checked
        self.ecx_in = ecx_in
        self.unit = machine.alloc(UNIT_SIZE)
        self.item = machine.alloc(ITEM_SIZE) if record else 0

    def arm(self, machine):
        """Seed the unit and the item record."""
        machine.mu.mem_write(self.unit, pattern(UNIT_SIZE))
        machine.w32(self.unit + UNIT_TYPE, self.unit_word)
        machine.w32(self.unit + UNIT_INVENTORY, self.inventory)
        if self.item:
            machine.mu.mem_write(self.item, pattern(ITEM_SIZE))
            machine.w32(self.item + ITEM_TYPE, self.item_type)
            machine.w32(self.item + ITEM_ID, self.item_id)


def entry_stack():
    """The ESP machine.call starts FUN_004c1c90 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


def slot_address():
    """The argument slot, the address `FUN_0063e490` is handed."""
    return entry_stack() + SLOT_SHIFT


def simulate(case, claim=None):
    """The calls one item free makes, the answer and the two registers the tail sets.

    ECX and EDX hold the id and the type when `FUN_00465ee0` is called, and both stay
    there: the hook answers with EAX alone.
    """
    events = []
    record = 0x10101010 if claim == "item_data_arg_wrong" else case.item
    if claim != "item_data_call_dropped":
        events.append(("item_data_byte44", case.ecx_in, record))
    hand = case.worn in HAND_SPOTS
    if claim == "worn_test_dropped":
        hand = True
    elif claim == "worn_test_inverted":
        hand = case.worn not in HAND_SPOTS
    elif claim == "worn_values_wrong":
        hand = case.worn in (4, 6)
    elif claim == "worn_second_dropped":
        hand = case.worn == 4
    if hand:
        head, item = case.inventory, case.item
        if claim == "hand_item_args_swapped":
            head, item = item, head
        if claim != "hand_item_call_dropped":
            events.append(("hand_item", head, item))
        unit, record = case.unit, case.item
        if claim == "hand_slot_args_wrong":
            unit, record = record, unit
        if claim != "hand_slot_call_dropped":
            events.append(("hand_slot", unit, record))
        layer_unit = 0x20202020 if claim == "layer_clear_unit_wrong" else case.unit
        layer_byte = 0 if claim == "layer_clear_byte_wrong" else case.hand_byte
        if claim != "layer_clear_call_dropped":
            events.append(("gfx_layer_flags_clear", layer_unit, layer_byte))
        slot = case.item if claim == "inv_slot_address_wrong" else slot_address()
        worn = case.worn + 1 if claim == "inv_slot_worn_wrong" else case.worn
        unit, head = case.unit, case.inventory
        if claim == "inv_slot_args_swapped":
            unit, head = head, unit
        if claim != "inv_slot_call_dropped":
            events.append(("inv_slot_item_by_mode", unit, head, slot, worn))

    found = 0x30303030 if claim == "reload_result_used" else case.found
    head, record = case.inventory, case.item
    if claim == "grid_remove_args_swapped":
        head, record = record, head
    if claim != "grid_remove_call_dropped":
        events.append(("grid_remove", head, record))
    if found and claim != "grid_null_test_dropped":
        if case.unit_word == 0 or claim == "unit_type_test_dropped":
            reload_arg = 0x50505050 if claim == "reload_arg_wrong" else case.inventory
            if claim != "reload_call_dropped":
                events.append(("reload", reload_arg))
        check_args = (CHECK_CODE, CHECK_FLAG) if claim == "check_args_wrong" else (CHECK_FLAG, CHECK_CODE)
        if claim != "check_call_dropped":
            events.append(("check", found, check_args[0], check_args[1], TEXT_AT))
        if case.checked == 0 or claim == "check_zero_test_dropped":
            unit, text = case.unit, found
            if claim == "release_args_swapped":
                unit, text = text, unit
            if claim != "release_call_dropped":
                events.append(("release", unit, text))
        head, worn = case.inventory, case.worn
        if claim == "slot_args_swapped":
            head, worn = worn, head
        if claim != "slot_call_dropped":
            events.append(("slot_note", head, worn))

    if case.item:
        ident = case.item_type if claim == "table_id_wrong" else case.item_id
        kind = case.item_id if claim == "table_type_wrong" else case.item_type
        if claim == "null_record_test_dropped":
            ident = kind = 0
    else:
        ident = NULL_TYPE if claim == "null_record_id_wrong" else NULL_ID
        kind = NULL_ID if claim == "null_record_type_wrong" else NULL_TYPE
    if claim != "table_remove_call_dropped":
        events.append(("unit_remove_table_a", ident, kind))
    return events, RETURNED, ident, kind


class World:
    """The rig: the eleven callees hooked, each answering from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(ITEM_DATA, self.on_item_data, 1)
        machine.hook(HAND_ITEM, self.handler("hand_item", 2), 2)
        machine.hook(HAND_SLOT, self.handler("hand_slot", 2), 2)
        machine.hook(LAYER_CLEAR, self.on_layer_clear, 0)
        machine.hook(INV_SLOT, self.handler("inv_slot_item_by_mode", 4), 4)
        machine.hook(GRID_REMOVE, self.handler("grid_remove", 2), 2)
        machine.hook(RELOAD, self.on_reload, 1)
        machine.hook(CHECK, self.handler("check", 4), 4)
        machine.hook(RELEASE, self.handler("release", 2), 2)
        machine.hook(SLOT_NOTE, self.handler("slot_note", 2), 2)
        machine.hook(TABLE_REMOVE, self.on_table_remove, 0)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def handler(self, label, count):
        """A hooked callee: log its stack arguments, answer from the case."""
        def run(machine):
            self.events.append((label, *[machine.arg(i) for i in range(count)]))
            return {"hand_slot": self.case.hand_byte, "grid_remove": self.case.found,
                    "check": self.case.checked}.get(label, 0)
        return run

    def reg(self, machine, constant):
        return machine.mu.reg_read(constant)

    def on_item_data(self, machine):
        self.events.append(("item_data_byte44", self.reg(machine, UC_X86_REG_ECX), machine.arg(0)))
        return self.case.worn

    def on_layer_clear(self, machine):
        self.events.append(("gfx_layer_flags_clear", self.reg(machine, UC_X86_REG_ECX),
                           self.reg(machine, UC_X86_REG_EDX)))
        return 0

    def on_reload(self, machine):
        self.events.append(("reload", machine.arg(0)))
        return self.case.reloaded

    def on_table_remove(self, machine):
        self.events.append(("unit_remove_table_a", self.reg(machine, UC_X86_REG_ECX),
                            self.reg(machine, UC_X86_REG_EDX)))
        return RETURNED


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real item free against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_ecx, want_edx = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.item, ecx=case.ecx_in, regs={"esi": case.unit}, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, 0),
                                 ("EDI", UC_X86_REG_EDI, 0), ("ESI", UC_X86_REG_ESI, case.unit),
                                 ("ECX", UC_X86_REG_ECX, want_ecx), ("EDX", UC_X86_REG_EDX, want_edx)):
        got = mu.reg_read(register)
        if got != want & 0xFFFFFFFF:
            diffs.append(f"{name} left at {got:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + ENTRY_BYTES + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                        # a hand item, the default
        Case(machine, worn=5),                                                 # the other hand
        Case(machine, worn=0),                                                 # not worn
        Case(machine, worn=3),                                                 # worn, but not a hand
        Case(machine, worn=6),                                                 # a spot above both hands
        Case(machine, worn=4, checked=1),                                      # the check answers non-zero
        Case(machine, worn=4, found=0),                                        # the grid keeps the item
        Case(machine, worn=4, unit_word=0),                                    # the unit word is 0
        Case(machine, worn=4, unit_word=0, checked=1),                         # both at once
        Case(machine, worn=0, record=False),                                   # a null record
        Case(machine, worn=6, record=False, unit_word=0),                      # a null record, no hand
        Case(machine, worn=4, inventory=0x700000, item_id=0x9abcdef0),         # another head and id
        Case(machine, worn=5, unit_word=0, hand_byte=0),                       # the hand byte is 0
        Case(machine, worn=4, item_type=7, item_id=3),                         # a record of another type
        Case(machine, worn=2, unit_word=0, found=0, checked=1),                # nothing runs past the grid
        Case(machine, worn=4, hand_byte=7, found=0x80000000),                  # a high grid result
    ]


def random_cases(rng, machine, count):
    """Items of other spots, heads, ids and callee answers."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          unit_word=rng.choice((0, 1, 2)),
                          inventory=rng.randrange(0, 1 << 32),
                          item_type=rng.choice((0, 4, 7)),
                          item_id=rng.randrange(0, 1 << 32),
                          worn=rng.randrange(0, 8),
                          hand_byte=rng.randrange(0, 8),
                          found=rng.choice((0, rng.randrange(0, 1 << 32))),
                          reloaded=rng.randrange(0, 1 << 32),
                          checked=rng.randrange(2),
                          record=rng.randrange(8),
                          ecx_in=rng.randrange(0, 1 << 32)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"unit word {case.unit_word}, head {case.inventory:#x}, record "
            f"{'set' if case.item else 'null'} type {case.item_type} id {case.item_id:#x}, worn "
            f"{case.worn}, hand byte {case.hand_byte}, grid {case.found:#x}, check {case.checked}")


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
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}")
        if args.count <= 20:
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