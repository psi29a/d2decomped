#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c1290: detach an item from its owner and clear the owner's layer flags.

    cd tools/emu && .venv/bin/python detach_item_from_owner.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x4c1290 0x4c12e5`, 2026-12-17) is: **ESI** the owner,
**EDI** the item, one stack byte the layer flag, `RET 4`. A null owner or a null item
returns with EAX left at what the caller entered with; the head at `[owner+0x60]` is
loaded into EAX before its null test, so a null head returns 0. Otherwise
`FUN_0063d2b0` (the wield bookkeeping removal, collision.md batch 25) runs
on the head and the item; a player owner (`[owner]` is 0) then discards `FUN_0063bef0`'s
answer on the head; the flag test `FUN_006280a0(item, 0x100, 0x96, file)` runs with its
answer dropped; `FUN_006277f0(owner, item)` takes the item's stats off the owner; and the
tail is the fastcall `FUN_0046f280` (gfx_layer_flags_clear, names.tsv) with the owner and
the stack byte, whose answer becomes the function's answer. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4c1290 0x4c12e5 /tmp/d.txt

# gaps-runs: 004c1290
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "owner_null_test_dropped",
    "item_null_test_dropped",
    "inventory_null_test_dropped",
    "hand_item_call_dropped",
    "hand_item_args_swapped",
    "player_test_dropped",
    "player_test_inverted",
    "reload_call_dropped",
    "reload_arg_wrong",
    "check_call_dropped",
    "check_args_swapped",
    "check_file_wrong",
    "release_call_dropped",
    "release_args_swapped",
    "layer_clear_call_dropped",
    "layer_clear_unit_wrong",
    "layer_clear_arg_wrong",
    "layer_clear_before_release",
    "guard_eax_zeroed",
)

FUNC = 0x4C1290
NAME = "detach_item_from_owner"
HAND_ITEM = 0x63D2B0                                   # FUN_0063d2b0, the wield bookkeeping
RELOAD = 0x63BEF0                                      # FUN_0063bef0, the inventory discard
CHECK = 0x6280A0                                       # FUN_006280a0, the item flag test
RELEASE = 0x6277F0                                     # FUN_006277f0, the stats off the owner
LAYER_CLEAR = 0x46F280                                 # FUN_0046f280, gfx_layer_flags_clear
UNIT_SIZE = 0x100
UNIT_TYPE = 0x0                                        # the word tested against 0 (a player)
UNIT_INVENTORY = 0x60                                  # the inventory head
CHECK_FLAG = 0x100
CHECK_CODE = 0x96
TEXT_AT = 0x6DAB78                                     # the .\UNIT\Item.cpp string
EBX_KEEP = 0xEB3EB3EB
ARG_BYTES = 4                                          # the one stack byte
ENTRY_BYTES = 4 + ARG_BYTES                            # the return word and the byte
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Case:
    """One call: the owner, the item, the head, the byte and the callee answers."""

    def __init__(self, machine, unit_word=1, inventory=0x33333333, owner=True, item=True,
                 layer_byte=7, layered=0x5A5A5A5A, eax_in=0x11111111,
                 ecx_in=0x22222222, edx_in=0x33333333):
        self.unit_word = unit_word
        self.inventory = inventory
        self.owner = owner
        self.item = item
        self.layer_byte = layer_byte
        self.layered = layered
        self.eax_in = eax_in
        self.ecx_in = ecx_in
        self.edx_in = edx_in
        self.unit = machine.alloc(UNIT_SIZE)
        self.item_ptr = machine.alloc(0x40) if item else 0

    def owner_ptr(self):
        return 0 if not self.owner else self.unit

    def arm(self, machine):
        """Seed the owner; the item record is opaque to this function."""
        if self.owner:
            machine.mu.mem_write(self.unit, pattern(UNIT_SIZE))
            machine.w32(self.unit + UNIT_TYPE, self.unit_word)
            machine.w32(self.unit + UNIT_INVENTORY, self.inventory)


def entry_stack():
    """The ESP machine.call starts FUN_004c1290 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


def simulate(case, claim=None):
    """The calls one detach makes, the answer and the three registers the tail leaves.

    A guard return leaves EAX, ECX and EDX at the incoming values; the body path leaves
    ECX the owner, EDX the layer byte and EAX the gfx_layer_flags_clear answer.
    """
    guarded = not (case.owner and case.item and case.inventory)
    if claim == "owner_null_test_dropped" and not case.owner:
        guarded = False
    elif claim == "item_null_test_dropped" and not case.item:
        guarded = False
    elif claim == "inventory_null_test_dropped" and not case.inventory:
        guarded = False
    if guarded:
        if case.owner and case.item:
            # the head guard fires after the load, so EAX holds the head (0)
            eax = 0 if claim == "guard_eax_zeroed" else case.inventory & 0xFFFFFFFF
        else:
            eax = 0 if claim == "guard_eax_zeroed" else case.eax_in
        return [], eax, case.ecx_in, case.edx_in

    events = []
    head, item = case.inventory, case.item_ptr
    if claim == "hand_item_args_swapped":
        head, item = item, head
    if claim != "hand_item_call_dropped":
        events.append(("hand_item", head, item))
    player = case.unit_word == 0
    if claim == "player_test_dropped":
        player = True
    elif claim == "player_test_inverted":
        player = case.unit_word != 0
    if player and claim != "reload_call_dropped":
        reload_arg = case.owner_ptr() if claim == "reload_arg_wrong" else case.inventory
        events.append(("reload", reload_arg))
    flag, code = (CHECK_CODE, CHECK_FLAG) if claim == "check_args_swapped" else (CHECK_FLAG, CHECK_CODE)
    text = TEXT_AT + 1 if claim == "check_file_wrong" else TEXT_AT
    if claim != "check_call_dropped":
        events.append(("check", case.item_ptr, flag, code, text))
    owner, item = case.owner_ptr(), case.item_ptr
    if claim == "release_args_swapped":
        owner, item = item, owner
    layer_unit = case.item_ptr if claim == "layer_clear_unit_wrong" else owner
    layer_arg = 0 if claim == "layer_clear_arg_wrong" else case.layer_byte
    release = [] if claim == "release_call_dropped" else [("release", owner, item)]
    clear = [] if claim == "layer_clear_call_dropped" else \
        [("gfx_layer_flags_clear", layer_unit, layer_arg)]
    if claim == "layer_clear_before_release":
        events += clear + release
    else:
        events += release + clear
    return events, case.layered, owner, layer_arg


class World:
    """The rig: the five callees hooked, each answering from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(HAND_ITEM, self.handler("hand_item", 2), 2)
        machine.hook(RELOAD, self.handler("reload", 1), 1)
        machine.hook(CHECK, self.handler("check", 4), 4)
        machine.hook(RELEASE, self.handler("release", 2), 2)
        machine.hook(LAYER_CLEAR, self.on_layer_clear, 0)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def handler(self, label, count):
        """A hooked callee: log its stack arguments, answer zero."""
        def run(machine):
            self.events.append((label, *[machine.arg(i) for i in range(count)]))
            return 0
        return run

    def on_layer_clear(self, machine):
        self.events.append(("gfx_layer_flags_clear",
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.layered


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real detach against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_ecx, want_edx = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.layer_byte, ecx=case.ecx_in, edx=case.edx_in,
                          regs={"esi": case.owner_ptr(), "edi": case.item_ptr,
                                "eax": case.eax_in, "ebx": EBX_KEEP}, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, EBX_KEEP),
                                 ("ESI", UC_X86_REG_ESI, case.owner_ptr()),
                                 ("EDI", UC_X86_REG_EDI, case.item_ptr),
                                 ("ECX", UC_X86_REG_ECX, want_ecx),
                                 ("EDX", UC_X86_REG_EDX, want_edx)):
        got = mu.reg_read(register)
        if got != want & 0xFFFFFFFF:
            diffs.append(f"{name} left at {got:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != entry_stack() + ENTRY_BYTES:
        diffs.append(f"ESP left at {left:#x}, the model wants {entry_stack() + ENTRY_BYTES:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                        # 0 the happy path
        Case(machine, unit_word=0),                                           # 1 a player: the reload runs
        Case(machine, unit_word=1, layer_byte=0x96, layered=0x77777777),      # 2 another byte and answer
        Case(machine, owner=False, eax_in=0x12345678),                        # 3 the null owner guard
        Case(machine, item=False),                                            # 4 the null item guard
        Case(machine, inventory=0),                                           # 5 the null head guard
        Case(machine, unit_word=2, inventory=0x700000, layer_byte=16),        # 6 another head, byte 16
        Case(machine, unit_word=0, layer_byte=0),                             # 7 a player, byte 0
    ]


def random_cases(rng, machine, count):
    """Owners, heads, bytes and answers of other shapes."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          unit_word=rng.choice((0, 1, 2)),
                          inventory=rng.choice((0, rng.randrange(0, 1 << 32))),
                          owner=rng.randrange(8) != 0,
                          item=rng.randrange(8) != 0,
                          layer_byte=rng.randrange(0, 32),
                          layered=rng.randrange(0, 1 << 32),
                          eax_in=rng.randrange(0, 1 << 32),
                          ecx_in=rng.randrange(0, 1 << 32),
                          edx_in=rng.randrange(0, 1 << 32)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"owner {'set' if case.owner else 'null'}, item "
            f"{'set' if case.item else 'null'}, head {case.inventory:#x}, unit word "
            f"{case.unit_word}, byte {case.layer_byte}, answer {case.layered:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=60)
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
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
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
