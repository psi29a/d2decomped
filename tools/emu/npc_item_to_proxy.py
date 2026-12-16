# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's move of an item into the NPC proxy inventory, FUN_00576650.

Run: cd tools/emu; .venv/bin/python -u npc_item_to_proxy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00576650

The step collision.md "Move an item off the NPC into the proxy inventory"
(batch 30) describes. ECX is the player, EDX the NPC, and the three stack
arguments are the item, the game and a flag; `RET 0xc`. A null item or a null
NPC returns at once, handing back the incoming EAX. Otherwise
`FUN_00536c50` (game, player, NPC) names the player's proxy inventory for
that vendor, and a null answer returns too. Then `FUN_00560420`
(`c2s_19_to_cursor`, names.tsv) runs with the item's id at +0xc, the address
of the item argument, two zeros, that inventory and a zero, with ECX the game
and EDX the NPC.

With the flag nonzero the item's +0xc8 takes bit 0x10, `FUN_00621000` marks
the NPC for update, `FUN_0063cc70` queues the item in the proxy inventory and
`FUN_00628170` sets its transient masks. With the flag zero `FUN_00557fd0`
detaches the item and frees it instead. The value the last call leaves in EAX
is the value returned.

Every callee is hooked and each records the registers and stack words it was
handed, and the +0xc8 write is read back after the run, so the lookup triple,
the six-argument move, the four calls of the flag path and the detach of the
other are part of what the cases pin. Fixed cases cover a flag set and clear,
a null item, a null NPC, a null proxy inventory, an id that differs from the
dword after it and a +0xc8 that already carries other bits; 20 more are
random. `--mutation-check` plants defects in the model and requires each to
be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x576650
PROXY_FIND = 0x536C50                           # the player's proxy inventory
MOVE_TO_CURSOR = 0x560420                       # c2s_19_to_cursor
UNIT_UPDATE = 0x621000                          # marks a unit for update
CHANGED_ADD = 0x63CC70                          # queues an item in an inventory
TRANSIENT_MASKS = 0x628170                      # transient masks of an item
DETACH_FREE = 0x557FD0                          # detach and free, no stack words
ITEM = 0x70                                     # the bytes of an item
GUID = 0x0C                                     # the item's id
GUID_NEAR = 0x10                                # the dword after the id
PERSISTENT = 0xC8                               # the item's persistent flags
OR_MASK = 0x10                                  # the bit the flag path sets
OR_MASK_OFF = 0x20                              # a planted wrong bit
ENTRY_EAX = 0x5A5A0000                          # what the guards hand back
KEEP_EBX = 0x42424242                           # a register the run must keep
KEEP_ESI = 0x51525354                           # a register the run must keep
KEEP_EDI = 0x61626364                           # a register the run must keep
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class Case:
    """One move: the two units, the item, the game, the flag and the answers."""

    def __init__(self, machine, proxy=0, flag=0, guid=0, keep=0x40,
                 item=True, npc=True, command=0, detached=0, plant=0):
        self.item = machine.alloc(max(ITEM, PERSISTENT + 4)) if item else 0
        self.npc = machine.alloc(ITEM) if npc else 0
        self.game = machine.alloc(8)
        self.player = machine.alloc(ITEM)
        self.proxy = proxy
        self.flag = flag & 0xFFFFFFFF
        self.guid = guid & 0xFFFFFFFF
        self.plant = plant & 0xFFFFFFFF
        self.keep = keep & 0xFFFFFFFF
        self.command = command & 0xFFFFFFFF
        self.detached = detached & 0xFFFFFFFF
        if self.item:
            machine.w32(self.item + GUID, self.guid)
            machine.w32(self.item + GUID_NEAR, self.plant)
            machine.w32(self.item + PERSISTENT, self.keep)


def entry_stack():
    """The ESP machine.call starts FUN_00576650 at: a return word and three arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 16


def model(stack, case, claim=None):
    """The events game.exe should record, its value, and the item's +0xc8."""
    events = []
    guarded = (case.item == 0 and claim != "item_guard_dropped")
    guarded = guarded or (case.npc == 0 and claim != "npc_guard_dropped")
    if guarded:
        return events, 0 if claim == "guard_value_zero" else ENTRY_EAX, case.keep
    game = case.player if claim == "find_operands_swapped" else case.game
    player = case.game if claim == "find_operands_swapped" else case.player
    vendor = case.item if claim == "find_vendor_wrong" else case.npc
    events.append(("find", game, player, vendor))
    if case.proxy == 0:
        if claim != "proxy_guard_dropped":
            return events, case.proxy, case.keep
    guid = case.plant if claim == "move_guid_wrong" else case.guid
    held = stack + 8 if claim == "move_item_wrong" else stack + 4
    stored = case.item if claim == "move_inventory_wrong" else case.proxy
    args = [guid, held, 0, 0, stored, 0]
    if claim == "move_zero_wrong":
        args[3] = 1
    if claim != "move_call_dropped":
        move_regs = (case.npc, case.game) if claim == "move_operands_swapped" else (case.game, case.npc)
        events.append(("move",) + move_regs + tuple(args))
    take = bool(case.flag)
    if claim == "flag_test_dropped":
        take = True
    elif claim == "flag_branch_inverted":
        take = not take
    if take:
        mask = 0 if claim == "or_dropped" else OR_MASK_OFF if claim == "or_mask_wrong" else OR_MASK
        if claim != "update_call_dropped":
            second = 0 if claim == "update_arg_wrong" else 1
            events.append(("update", case.npc, second))
        if claim != "changed_call_dropped":
            pair = (case.item, case.proxy) if claim == "changed_args_swapped" else (case.proxy, case.item)
            events.append(("changed",) + pair)
        if claim != "masks_call_dropped":
            third = 0 if claim == "masks_arg_wrong" else 1
            events.append(("masks", case.item, 1, third))
        return events, case.command, case.keep | mask
    if claim != "detach_call_dropped":
        pair = (case.item, case.game) if claim == "detach_args_swapped" else (case.game, case.item)
        events.append(("detach",) + pair)
    return events, case.detached, case.keep


class World:
    """The rig: the six callees, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(PROXY_FIND, self.on_find, 1)
        machine.hook(MOVE_TO_CURSOR, self.on_move, 6)
        machine.hook(UNIT_UPDATE, self.on_update, 2)
        machine.hook(CHANGED_ADD, self.on_changed, 2)
        machine.hook(TRANSIENT_MASKS, self.on_masks, 3)
        machine.hook(DETACH_FREE, self.on_detach, 0)

    def reset(self, case):
        """Arm the rig with one case's answers."""
        self.events = []
        self.case = case
        if case.item:
            self.machine.w32(case.item + PERSISTENT, case.keep)

    def on_find(self, machine):
        self.events.append(("find", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case.proxy

    def on_move(self, machine):
        self.events.append(("move", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4), machine.arg(5)))
        return 0

    def on_update(self, machine):
        self.events.append(("update", machine.arg(0), machine.arg(1)))
        return 0

    def on_changed(self, machine):
        self.events.append(("changed", machine.arg(0), machine.arg(1)))
        return 0

    def on_masks(self, machine):
        self.events.append(("masks", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.command

    def on_detach(self, machine):
        self.events.append(("detach", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.detached


def verify(machine, world, case, claim=None):
    """One real move against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events, want, persistent = model(sp, case, claim)
    left_want = sp + 4 if claim == "stack_words_wrong" else sp + 16
    got = machine.call(ADDR, case.item, case.game, case.flag, limit=CALL_LIMIT,
                       ecx=case.player, edx=case.npc,
                       regs={"eax": ENTRY_EAX, "ebx": KEEP_EBX, "esi": KEEP_ESI,
                             "edi": KEEP_EDI})
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    if got != want:
        diffs.append(f"EAX left at {got:#x}, the model wants {want:#x}")
    if case.item:
        after = machine.r32(case.item + PERSISTENT)
        if after != persistent:
            diffs.append(f"item +0xc8 left at {after:#x}, the model wants {persistent:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != left_want:
        diffs.append(f"ESP left at {left:#x}, the model wants {left_want:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, wanted in ((UC_X86_REG_ESI, KEEP_ESI), (UC_X86_REG_EDI, KEEP_EDI),
                             (UC_X86_REG_EBX, KEEP_EBX), (UC_X86_REG_EBP, 0)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} moved (wanted {wanted:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "item_guard_dropped",
    "npc_guard_dropped",
    "guard_value_zero",
    "find_operands_swapped",
    "find_vendor_wrong",
    "proxy_guard_dropped",
    "move_guid_wrong",
    "move_item_wrong",
    "move_inventory_wrong",
    "move_zero_wrong",
    "move_call_dropped",
    "move_operands_swapped",
    "flag_test_dropped",
    "flag_branch_inverted",
    "or_dropped",
    "or_mask_wrong",
    "update_call_dropped",
    "update_arg_wrong",
    "changed_call_dropped",
    "changed_args_swapped",
    "masks_call_dropped",
    "masks_arg_wrong",
    "detach_call_dropped",
    "detach_args_swapped",
    "stack_words_wrong",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, proxy=machine.alloc(0x44), flag=1, guid=0x11,
             command=0x77, detached=0x88),                        # the flag set
        Case(machine, proxy=machine.alloc(0x44), flag=0, guid=0x12,
             command=0x77, detached=0x88),                        # the flag clear
        Case(machine, item=False, proxy=machine.alloc(0x44)),      # a null item
        Case(machine, npc=False, proxy=machine.alloc(0x44)),       # a null NPC
        Case(machine, proxy=0, flag=1, guid=0x13),                 # no proxy inventory
        Case(machine, proxy=0, flag=0, guid=0x13),
        Case(machine, proxy=machine.alloc(0x44), flag=1, guid=0x14,
             plant=0x99, command=0x77),                           # the id and the dword after it
        Case(machine, proxy=machine.alloc(0x44), flag=1, guid=0,
             keep=0x40, command=0x77),                            # other bits at +0xc8
        Case(machine, proxy=machine.alloc(0x44), flag=0, keep=0x300),
    ]


def random_cases(rng, machine, count):
    """Random moves: ids, flags and which answer comes back."""
    cases = []
    for _ in range(count):
        pick = rng.randrange(16)
        if pick == 0:
            cases.append(Case(machine, item=False, proxy=machine.alloc(0x44)))
        elif pick == 1:
            cases.append(Case(machine, npc=False, proxy=machine.alloc(0x44)))
        else:
            cases.append(Case(machine,
                              proxy=rng.choice((0, machine.alloc(0x44))),
                              flag=rng.randrange(2),
                              guid=rng.randrange(0x100000),
                              keep=rng.randrange(0x1000),
                              command=rng.randrange(0x10000),
                              detached=rng.randrange(0x10000),
                              plant=rng.randrange(0x100000)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"item {case.item:#x}, npc {case.npc:#x}, game {case.game:#x}, "
            f"proxy {case.proxy:#x}, flag {case.flag:#x}, id {case.guid:#x}, "
            f"+0xc8 {case.keep:#x}, command {case.command:#x}, detached {case.detached:#x}")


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
    print(f"ok: {len(cases)} cases for FUN_00576650 npc_item_to_proxy")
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
                raise SystemExit(f"UNCATCHED FUN_00576650.{claim}")
            print(f"caught FUN_00576650.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()