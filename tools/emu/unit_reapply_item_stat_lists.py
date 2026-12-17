# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's item stat list reapply, FUN_00577470.

Run: cd tools/emu; .venv/bin/python -u unit_reapply_item_stat_lists.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00577470

The clearing call of npc-menu.md's dead-merc resurrect (the one XrefsTo
site, 0x579b7f, in `FUN_00579aa0`), read in collision.md batch 30 as
"Re-apply item stat lists on a unit". ECX the unit, plain `RET`, returns 1
(0 for a null unit or a null inventory at +0x60).

It walks the inventory with `FUN_0063b2c0` (the first node), then per node
`FUN_0063dfa0` (the next) and `FUN_0063dfd0` (the node's item). An item
whose first word is 4 goes through `FUN_00625820(item, &out)`; when that
finds an attached stat list it writes the layer word at &out and returns
nonzero, the unit then runs `FUN_006277f0(unit, item)` (detach) and
`FUN_00627910(unit, item, out)` (reattach at the layer). The walk ends when
the next node is 0, and the answer is 1 on the walk paths.

The rig hooks the six callees; the owner hook writes the case's layer word
through the &out pointer, so the layer flow into the reattach call is part
of what the cases pin. Fixed cases cover a mixed walk, a null unit, a null
inventory, an empty walk, a type gate miss, an owner that finds no list, a
null item and a two-node mix; more are random. `--mutation-check` plants
defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x577470
FIRST = 0x63B2C0                               # the inventory's first node
NEXT = 0x63DFA0                                # a node's next node
ITEM = 0x63DFD0                                # a node's item
OWNER = 0x625820                               # owner lookup (item, &out)
DETACH = 0x6277F0                              # detach(unit, item)
UPDATE = 0x627910                              # reattach(unit, item, out)
UNIT_SIZE = 0x68                               # the unit block (up to +0x60)
INV_SIZE = 8                                   # the inventory block
NODE_SIZE = 8                                  # a walk node
ITEM_SIZE = 8                                  # an item block (the type word)
GUARD_SIZE = 16
GUARD_FILL = 0xB7
INV_MARKER = 0x5A5A0001                        # what the rig leaves in the inventory
KEEP_EBX = 0x12345678                          # a register the run must keep
KEEP_ESI = 0x9ABCDEF0                          # a register the run must restore
KEEP_EDI = 0x51525354                          # a register the run must keep
LIMIT = 200
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One reapply: the unit, the inventory walk and the layer words."""

    def __init__(self, machine, unit_on=True, inv_on=True, types=(4, 5, 4),
                 owner_ok=(1, 1, 1), item_null=(), out_value=0x2A, out_values=None,
                 detach_result=0x11, update_result=0x22, first_zero=False):
        self.first_zero = first_zero
        self.unit = machine.alloc(UNIT_SIZE + GUARD_SIZE) if unit_on else 0
        self.inv = machine.alloc(INV_SIZE + GUARD_SIZE) if inv_on else 0
        self.nodes = [machine.alloc(NODE_SIZE + GUARD_SIZE) for _ in types]
        self.items = []
        for index, item_type in enumerate(types):
            if index in item_null:
                self.items.append(0)
            else:
                block = machine.alloc(ITEM_SIZE + GUARD_SIZE)
                machine.view("unit", block).type = item_type & 0xFFFFFFFF
                self.items.append(block)
        self.types = tuple(types)
        self.owner_ok = tuple(1 if flag else 0 for flag in owner_ok)
        self.out_value = out_value & 0xFFFFFFFF
        self.out_values = tuple(v & 0xFFFFFFFF for v in out_values) if out_values else tuple(
            self.out_value for _ in types)
        self.detach_result = detach_result & 0xFFFFFFFF
        self.update_result = update_result & 0xFFFFFFFF
        self.arm(machine)

    def arm(self, machine):
        """Put the blocks back the way the reapply starts from."""
        if self.unit:
            machine.mu.mem_write(self.unit + UNIT_SIZE,
                                 bytes((GUARD_FILL,)) * GUARD_SIZE)
            machine.view("unit", self.unit).inventory = self.inv
        if self.inv:
            machine.mu.mem_write(self.inv + INV_SIZE,
                                 bytes((GUARD_FILL,)) * GUARD_SIZE)
            machine.w32(self.inv, INV_MARKER)
        for node in self.nodes:
            machine.mu.mem_write(node + NODE_SIZE,
                                 bytes((GUARD_FILL,)) * GUARD_SIZE)
        for item in self.items:
            if item:
                machine.mu.mem_write(item + ITEM_SIZE,
                                     bytes((GUARD_FILL,)) * GUARD_SIZE)


def predict(case, claim=None):
    """The calls, the answer and the inventory word after the run."""
    calls = []
    inv_after = 0 if claim == "inv_word_cleared" else case.inv
    if not case.unit:
        answer = 1 if claim == "null_unit_returns_one" else 0
        return ("done", answer, calls, inv_after)
    if not case.inv:
        answer = 1 if claim == "null_inv_returns_one" else 0
        return ("done", answer, calls, inv_after)
    if claim != "first_skipped":
        calls.append(("first", case.inv))
    walked = case.nodes and not case.first_zero
    if not walked:
        if claim == "first_zero_walks" and case.nodes:
            for node in case.nodes:
                calls.append(("next", node))
                calls.append(("item", node))
        answer = 2 if claim == "walk_answer_wrong" else 1
        return ("done", answer, calls, inv_after)
    for index, node in enumerate(case.nodes):
        if claim == "next_order_swapped":
            calls.append(("item", node))
            calls.append(("next", node))
        else:
            calls.append(("next", node))
            item_node = case.nodes[(index + 1) % len(case.nodes)] \
                if claim == "item_of_wrong_node" else node
            calls.append(("item", item_node))
        item = case.items[index]
        if item and (case.types[index] == 4 or claim == "type_gate_wrong"):
            if claim != "owner_dropped":
                calls.append(("owner", item))
            if case.owner_ok[index] or claim == "owner_zero_still_updates":
                if claim != "detach_dropped":
                    pair = (case.unit, item)
                    if claim == "detach_args_swapped":
                        pair = (item, case.unit)
                    calls.append(("detach",) + pair)
                if claim != "update_dropped":
                    out = case.out_values[index]
                    if claim == "update_out_zero":
                        out = 0
                    elif claim == "update_out_wrong":
                        out = (case.out_values[index] + 1) & 0xFFFFFFFF
                    triple = (case.unit, item, out)
                    if claim == "update_args_swapped":
                        triple = (item, case.unit, out)
                    calls.append(("update",) + triple)
    answer = 2 if claim == "walk_answer_wrong" else 1
    return ("done", answer, calls, inv_after)


def run(machine, case):
    return machine.call(FUNC, limit=LIMIT, ecx=case.unit,
                        regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI})


class World:
    """The rig: the six callees, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        machine.hook(FIRST, self.on_first, 1)
        machine.hook(NEXT, self.on_next, 1)
        machine.hook(ITEM, self.on_item, 1)
        machine.hook(OWNER, self.on_owner, 2)
        machine.hook(DETACH, self.on_detach, 2)
        machine.hook(UPDATE, self.on_update, 3)

    def reset(self, case):
        self.calls = []
        self.case = case
        case.arm(self.machine)
        self.node_of = {node: index for index, node in enumerate(case.nodes)}
        self.item_of = {item: index for index, item in enumerate(case.items) if item}

    def on_first(self, machine):
        self.calls.append(("first", machine.arg(0)))
        if self.case.first_zero or not self.case.nodes:
            return 0
        return self.case.nodes[0]

    def on_next(self, machine):
        self.calls.append(("next", machine.arg(0)))
        index = self.node_of[machine.arg(0)]
        return self.case.nodes[index + 1] if index + 1 < len(self.case.nodes) else 0

    def on_item(self, machine):
        self.calls.append(("item", machine.arg(0)))
        return self.case.items[self.node_of[machine.arg(0)]]

    def on_owner(self, machine):
        self.calls.append(("owner", machine.arg(0)))
        index = self.item_of[machine.arg(0)]
        if self.case.owner_ok[index]:
            machine.w32(machine.arg(1), self.case.out_values[index])
            return 1
        return 0

    def on_detach(self, machine):
        self.calls.append(("detach", machine.arg(0), machine.arg(1)))
        return self.case.detach_result

    def on_update(self, machine):
        self.calls.append(("update", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.update_result


def verify(machine, world, case, claim=None):
    """One real reapply against the model, or against a bent model when claimed."""
    world.reset(case)
    _kind, answer, want_calls, want_inv = predict(case, claim)
    got = run(machine, case)
    diffs = []
    if world.calls != want_calls:
        diffs.append(f"the calls were {world.calls}, the model wants {want_calls}")
    if case.unit:
        inv_after = machine.view("unit", case.unit).inventory
        if inv_after != want_inv:
            diffs.append(f"the inventory word is {inv_after:#x}, "
                         f"the model wants {want_inv:#x}")
    guards = [(case.unit, UNIT_SIZE), (case.inv, INV_SIZE)]
    guards += [(node, NODE_SIZE) for node in case.nodes]
    guards += [(item, ITEM_SIZE) for item in case.items if item]
    for base, size in guards:
        if base:
            tail = machine.read(base + size, GUARD_SIZE)
            if tail != bytes((GUARD_FILL,)) * GUARD_SIZE:
                diffs.append(f"the guard tail at {base + size:#x} is {tail.hex()}")
    if got != answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != FINAL_ESP:
        diffs.append(f"ESP left at {left:#x}, the model wants {FINAL_ESP:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    ebx_want = KEEP_EBX + 1 if claim == "ebx_clobbered" else KEEP_EBX
    esi_want = KEEP_ESI + 1 if claim == "esi_clobbered" else KEEP_ESI
    edi_want = KEEP_EDI + 1 if claim == "edi_clobbered" else KEEP_EDI
    ebp_want = 1 if claim == "ebp_clobbered" else 0
    for register, wanted in ((UC_X86_REG_EBX, ebx_want), (UC_X86_REG_ESI, esi_want),
                             (UC_X86_REG_EDI, edi_want), (UC_X86_REG_EBP, ebp_want)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {wanted:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "null_unit_returns_one",
    "null_inv_returns_one",
    "first_skipped",
    "first_zero_walks",
    "next_order_swapped",
    "item_of_wrong_node",
    "type_gate_wrong",
    "owner_dropped",
    "owner_zero_still_updates",
    "detach_dropped",
    "detach_args_swapped",
    "update_dropped",
    "update_out_zero",
    "update_out_wrong",
    "update_args_swapped",
    "walk_answer_wrong",
    "inv_word_cleared",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                             # the mixed walk
        Case(machine, unit_on=False),                              # a null unit
        Case(machine, inv_on=False),                               # a null inventory
        Case(machine, types=()),                                   # an empty walk
        Case(machine, types=(3, 4), owner_ok=(1, 1)),              # a type gate miss
        Case(machine, types=(4,), owner_ok=(0,)),                  # no stat list found
        Case(machine, types=(4,), item_null=(0,)),                 # a null item
        Case(machine, types=(4, 4), owner_ok=(0, 1), out_value=0x77),  # the two-node mix
        Case(machine, types=(4, 4), owner_ok=(1, 1), out_values=(0x66, 0x77)),  # two owners, distinct layers
        Case(machine, types=(4, 5), first_zero=True),               # the first node missing
    ]


def random_cases(rng, machine, count):
    """Random reapplies: the unit, the walk and the layer words."""
    cases = []
    for _ in range(count):
        depth = rng.randrange(5)
        types = tuple(rng.choice((0, 3, 4, 4, 5, 0xFFFF)) for _ in range(depth))
        owner_ok = tuple(rng.randrange(2) for _ in range(depth))
        nulls = tuple(i for i in range(depth) if rng.random() < 0.2)
        cases.append(Case(machine,
                          unit_on=rng.random() < 0.9,
                          inv_on=rng.random() < 0.9,
                          types=types,
                          owner_ok=owner_ok,
                          item_null=nulls,
                          out_value=rng.choice((0, 1, 0x2A, rng.randrange(0x100))),
                          detach_result=rng.choice((0, 1, rng.randrange(0x40))),
                          update_result=rng.choice((0, 1, rng.randrange(0x40)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"unit {case.unit:#x}, inv {case.inv:#x}, nodes {len(case.nodes)}, "
            f"types {case.types}, owner_ok {case.owner_ok}, "
            f"null items {tuple(i for i, item in enumerate(case.items) if not item)}, "
            f"layers {case.out_values}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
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
    print(f"ok: {len(cases)} cases for FUN_00577470 unit_reapply_item_stat_lists")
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
                raise SystemExit(f"UNCATCHED FUN_00577470.{claim}")
            print(f"caught FUN_00577470.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()