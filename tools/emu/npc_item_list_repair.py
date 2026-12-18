#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00576c30: the NPC item-list repair pass (UNIT/SUNITNPC.CPP).

    cd tools/emu && .venv/bin/python npc_item_list_repair.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x576c30 0x576cd0`, 2026-12-17, and
collision.md batch 30) is: **ECX** the owning unit, **EDX** the inventory to
walk, plain `RET`. `FUN_0063b2c0` (the first-item walker, one stack argument
the inventory) answers the first node; a null answer ends the body. Per node:
`FUN_0063dfd0(node)` turns the node into its carried item (**ESI**),
`FUN_0063dfa0(node)` fetches the next node, and a non-null item gets bit 0x4
OR'd into its `+0xc8` flag word. Then `FUN_0055f590(item,
".\\UNIT\\SUNITNPC.CPP", 0x2da)` runs and a non-zero result gives
`FUN_006280d0(item, 1, 1)`; last `FUN_0063cc70` (inv_changed_add) takes the
unit's `+0x60` inventory and the item. The answer is the last call's result
(walk's when the first node is null), **ECX** the last item (the unit on the
early path) and **EDX** the file string. XrefsTo measured the two call sites
`005794dd` and `005794fe`, both in `FUN_00579430`. Re-check:

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x576c30 0x576cd0 /tmp/d.txt

# gaps-runs: 00576c30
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
    "walk_dropped",
    "walk_arg_wrong",
    "node_item_dropped",
    "node_next_dropped",
    "next_skip_wrong",
    "flag_bit_wrong",
    "flag_write_dropped",
    "check_zero_test_dropped",
    "set_flag_call_dropped",
    "set_flag_args_wrong",
    "inv_add_dropped",
    "inv_add_arg_swapped",
    "exit_ecx_wrong",
    "last_answer_wrong",
    "early_answer_wrong",
)

FUNC = 0x576C30
NAME = "npc_item_list_repair"
WALK = 0x63B2C0                          # FUN_0063b2c0, the first-item walker
NODE_ITEM = 0x63DFD0                     # FUN_0063dfd0, node to carried item
NODE_NEXT = 0x63DFA0                     # FUN_0063dfa0, node to next node
CHECK = 0x55F590                         # FUN_0055f590, the item check
SET_FLAG = 0x6280D0                      # FUN_006280d0, the flag word OR/AND
INV_ADD = 0x63CC70                       # FUN_0063cc70, inv_changed_add
FILE_STR = 0x6E15F0                      # ".\UNIT\SUNITNPC.CPP"
CHECK_LINE = 0x2DA                       # 730
UNIT_INV = 0x60                          # the unit's own inventory
FLAG_WORD = 0xC8                         # the item's flag word
FLAG_BIT = 4
UNIT_SIZE = 0x100
ITEM_SIZE = 0x100
NODE_BASE = 0x31000000                   # nodes are values; the body passes them on
NODE_STEP = 0x100
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CALL_LIMIT = 20000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Case:
    """One call: the unit, the inventory and a chain of (item seed, check
    answer) pairs; a null seed gives a null carried item."""

    def __init__(self, machine, chain=(), unit_inv=0x55550000, inv_answer=0x99990000,
                 ininventory=0x66660000):
        self.unit = machine.alloc(UNIT_SIZE)
        machine.mu.mem_write(self.unit, pattern(UNIT_SIZE))
        machine.w32(self.unit + UNIT_INV, unit_inv)
        self.unit_inv = unit_inv
        self.inv_answer = inv_answer & 0xFFFFFFFF
        self.ininventory = ininventory
        self.chain = tuple(chain)
        self.nodes, self.item_of, self.next_of, self.pos = [], {}, {}, {}
        self.items, self.item_seed, self.checks = [], {}, {}
        for index, (seed, check) in enumerate(chain):
            node = NODE_BASE + index * NODE_STEP
            self.nodes.append(node)
            if seed is None:
                self.item_of[node] = 0
            else:
                addr = machine.alloc(ITEM_SIZE)
                machine.mu.mem_write(addr, pattern(ITEM_SIZE))
                machine.w32(addr + FLAG_WORD, seed)
                self.item_of[node] = addr
                self.items.append(addr)
                self.item_seed[addr] = seed
            self.checks[self.item_of[node]] = check
        for index, node in enumerate(self.nodes):
            self.next_of[node] = self.nodes[index + 1] if index + 1 < len(self.nodes) else 0
            self.pos[node] = index
        self.first = self.nodes[0] if chain else 0


def simulate(case, claim=None):
    """The calls the body makes, the answer, the two registers the tail leaves
    and the flag words the items get."""
    events, flags = [], {}
    if claim != "walk_dropped":
        inv = 0 if claim == "walk_arg_wrong" else case.ininventory
        events.append(("walk", inv))
    node = case.first
    last_item, answer = case.unit, 0
    if node:
        while node:
            item = case.item_of[node]
            nxt = case.next_of[node]
            if claim == "next_skip_wrong":
                index = case.pos[node]
                nxt = case.nodes[index + 2] if index + 2 < len(case.nodes) else 0
            if claim != "node_item_dropped":
                events.append(("node_item", node))
            if claim != "node_next_dropped":
                events.append(("node_next", node))
            if item:
                bit = 8 if claim == "flag_bit_wrong" else FLAG_BIT
                if claim != "flag_write_dropped":
                    flags[item] = case.item_seed[item] | bit
            events.append(("check", item, FILE_STR, CHECK_LINE))
            run_set = case.checks.get(item, 0) != 0
            if claim == "check_zero_test_dropped":
                run_set = True
            if run_set and claim != "set_flag_call_dropped":
                args = (item, 0, 0) if claim == "set_flag_args_wrong" else (item, 1, 1)
                events.append(("set_flag", *args))
            args = (case.unit_inv, item)
            if claim == "inv_add_arg_swapped":
                args = (item, case.unit_inv)
            if claim != "inv_add_dropped":
                events.append(("inv_changed_add", *args))
            last_item = item
            node = nxt
        answer = 0 if claim == "last_answer_wrong" else case.inv_answer
        ecx = case.unit if claim == "exit_ecx_wrong" else last_item
        return events, answer, ecx, FILE_STR, flags
    answer = 1 if claim == "early_answer_wrong" else 0
    return events, answer, case.unit, case.ininventory, flags


class World:
    """The rig: the six callees hooked, each answering from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(WALK, self.on_walk, 1)
        machine.hook(NODE_ITEM, self.on_node_item, 1)
        machine.hook(NODE_NEXT, self.on_node_next, 1)
        machine.hook(CHECK, self.on_check, 1)
        machine.hook(SET_FLAG, self.on_set_flag, 3)
        machine.hook(INV_ADD, self.on_inv_add, 2)

    def reset(self, case):
        self.events = []
        self.case = case

    def reg(self, machine, constant):
        return machine.mu.reg_read(constant)

    def on_walk(self, machine):
        self.events.append(("walk", machine.arg(0)))
        return self.case.first

    def on_node_item(self, machine):
        node = machine.arg(0)
        self.events.append(("node_item", node))
        return self.case.item_of[node]

    def on_node_next(self, machine):
        node = machine.arg(0)
        self.events.append(("node_next", node))
        return self.case.next_of[node]

    def on_check(self, machine):
        item = self.reg(machine, UC_X86_REG_ECX)
        self.events.append(("check", item, self.reg(machine, UC_X86_REG_EDX), machine.arg(0)))
        return self.case.checks.get(item, 0)

    def on_set_flag(self, machine):
        self.events.append(("set_flag", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def on_inv_add(self, machine):
        self.events.append(("inv_changed_add", machine.arg(0), machine.arg(1)))
        return self.case.inv_answer


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_ecx, want_edx, want_flags = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, ecx=case.unit, edx=case.ininventory,
                          regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP},
                          limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, EBX_KEEP),
                                 ("ESI", UC_X86_REG_ESI, ESI_KEEP), ("EDI", UC_X86_REG_EDI, EDI_KEEP),
                                 ("ECX", UC_X86_REG_ECX, want_ecx), ("EDX", UC_X86_REG_EDX, want_edx)):
        got = mu.reg_read(register)
        if got != (want & 0xFFFFFFFF):
            diffs.append(f"{name} left at {got:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != BASE:
        diffs.append(f"ESP left at {left:#x}, the model wants {BASE:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    for item in case.items:
        got = machine.r32(item + FLAG_WORD)
        want = want_flags.get(item, case.item_seed[item])
        if got != (want & 0xFFFFFFFF):
            diffs.append(f"the flag word of {item:#x} left at {got:#x}, the model wants "
                         f"{want & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, chain=((0x100, 0x1234), (0x200, 0x5678))),               # a two-node chain
        Case(machine, chain=((0x300, 0),)),                                     # a zero check answer
        Case(machine),                                                          # a null first node
        Case(machine, chain=((None, 0x77770000),)),                             # a null carried item
        Case(machine, chain=((0x400, 1), (0x500, 1), (0x600, 0))),              # a three-node chain
        Case(machine, chain=((0xFB, 0),)),                                       # a flag word with bits
        Case(machine, chain=((0, 0xFFFFFFFF),)),                                # a seed of 0
    ]


def random_cases(rng, machine, count):
    """Chains, units, inventories and check answers of other shapes."""
    cases = []
    for _ in range(count):
        chain = []
        for _ in range(rng.randrange(4)):
            seed = rng.choice((None, 0, rng.randrange(0, 1 << 32)))
            check = rng.choice((0, rng.randrange(0, 1 << 32)))
            chain.append((seed, check))
        cases.append(Case(machine,
                          chain=tuple(chain),
                          unit_inv=rng.choice((0, rng.randrange(0, 1 << 32))),
                          inv_answer=rng.choice((0, rng.randrange(0, 1 << 32))),
                          ininventory=rng.choice((0, rng.randrange(0, 1 << 32)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    chain = " ".join(f"{'null' if seed is None else format(seed, '#x')}/{format(check, '#x')}"
                     for seed, check in case.chain)
    return (f"unit {case.unit:#x} inv {case.unit_inv:#x}, walk inv {case.ininventory:#x}, chain "
            f"[{chain}], inv answer {case.inv_answer:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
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
