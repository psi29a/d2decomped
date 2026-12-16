# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's room unit-list sort, FUN_0064c0c0.

Run: cd tools/emu; .venv/bin/python -u room_unit_list_sort.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0064c0c0

drlg.md:1479 reads it: `FUN_00619ea0(room1)` calls `FUN_0064c0c0` to sort the
primary unit list at room1 +0x74 by `FUN_006206b0`'s y value (links +0xe8),
then returns its head. This row adds the reading from the disassembly and the
oracle run. Read from the disassembly (148 bytes, 0x64c0c0..0x64c153), from
`FUN_00619f60` (the head-cell accessor drlg.md:1490 reads as returning room1
+0x74) and from the key `FUN_006206b0` (the unit's type picks the record's word
at +0x8 or `FUN_006489d0` on it). Run by `tools/emu/room_unit_list_sort.py`
(`--mutation-check`), which hooks the head accessor with the room in ECX and
the key getter with the node on the stack, seeds a room, a head cell and a
chain of nodes with scripted keys, then reads the links, the cell and the
registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x64c0c0 0x64c160`.

The one stack word is the room and the body ends on `RET 4`. `FUN_00619f60`
gives the address of the list head and the body walks the chain through the
+0xe8 link, comparing the signed key of the current node with the signed key of
its successor: a successor whose key is lower moves in front of the current
node, which splices it there and leaves the current node where it was. EBX
holds the node in front of the current one, so the first splice writes the head
cell and later splices write that node's link. The pass runs once. A flag is
set on each splice and compared with the zero successor at 0x64c146, and both
routes reach the epilogue, so the flag decides nothing. EBX, ESI, EDI and EBP
are pushed and popped; EDX keeps its incoming zero. The
returned EAX is the head-cell address when the run made no key call or when a
first splice ended the pass, and the last key answer otherwise. Re-check the
flag with the same command and the lines at 0x64c142..0x64c14b.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EBP)

import emu

FUNC = 0x64C0C0                                # the room unit-list sort
NAME = "room_unit_list_sort"
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
HEAD_GET = 0x619F60                            # the head-cell accessor
KEY_GET = 0x6206B0                             # the node's key
LINK = 0xE8                                    # the chain link drlg.md:1479 names
ALT_LINK = 0xE0                                # the slot a wrong offset would read
CELL_SLOT = 0x4                                # the slot a wrong offset would read in the cell
ROOM_SLOT = 0x74                               # the room field drlg.md names
KEEP_EBX = 0x40000011                          # a register the run must restore
KEEP_EDI = 0x50000022                          # a register the run must restore
KEEP_ESI = 0x60000033                          # a register the run must restore
KEEP_EBP = 0x70000044                          # a register the run must restore
NODE_SIZE = 0x100                              # the bytes of a node block
ROOM_SIZE = 0x80                               # the bytes of the room block
CELL_SIZE = 0x20                               # the bytes of the head cell
MASK = 0xFFFFFFFF
SIGN = 0x80000000
ENTRY_BYTES = 8                                # a return word and the room
CALL_LIMIT = 200000
LOOP_CAP = 4096
PASS_CAP = 4


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 7 + 3) & 0xFF) for i in range(size))


def signed(word):
    """The key as the CMP at 0x64c0ff reads it: a signed 32-bit value."""
    return word - 0x100000000 if word & SIGN else word


class Case:
    """One sort: a room, a head cell and a chain of nodes with scripted keys."""

    def __init__(self, machine, keys=(3, 1, 2), head=0):
        self.room = machine.alloc(ROOM_SIZE)
        self.cell = machine.alloc(CELL_SIZE)
        self.decoy = machine.alloc(NODE_SIZE)
        self.nodes = [machine.alloc(NODE_SIZE) for _ in keys]
        self.keys = list(keys)
        self.head = 0 if head else (self.nodes[0] if self.nodes else 0)
        self.links = {node: self.next_of(index) for index, node in enumerate(self.nodes)}
        self.key_map = {node: key & MASK for node, key in zip(self.nodes, self.keys, strict=True)}

    def next_of(self, index):
        """The node after this one in the starting chain, or zero at the tail."""
        return self.nodes[index + 1] if index + 1 < len(self.nodes) else 0

    def arm(self, machine):
        """Write the room, the cell and the chain the way a sort starts."""
        machine.mu.mem_write(self.room, pattern(ROOM_SIZE))
        machine.mu.mem_write(self.decoy, pattern(NODE_SIZE))
        machine.w32(self.decoy + LINK, 0)
        machine.w32(self.decoy + ALT_LINK, 0)
        machine.view("room", self.room).units = 0
        for node in self.nodes:
            machine.mu.mem_write(node, pattern(NODE_SIZE))
            machine.view("unit", node).room_next = self.links[node]
            machine.w32(node + ALT_LINK, 0)
        machine.w32(self.cell, self.head)
        machine.w32(self.cell + CELL_SLOT, self.decoy)


def simulate(case, claim=None):
    """The calls, the links, the head cell and the returned EAX a run should leave."""
    events = []
    link = {node: case.links.get(node, 0) for node in case.nodes + [case.decoy]}
    if claim == "link_offset_wrong":
        link = {node: 0 for node in case.nodes + [case.decoy]}
    head = case.head
    if claim == "head_read_from_room":
        head = 0
    elif claim == "head_cell_offset_wrong":
        head = case.decoy
    if claim != "head_call_dropped":
        events.append(("head", case.room))
    cell_value = case.head
    answer = case.cell
    swaps = 0
    cached = None
    for pass_index in range(PASS_CAP):
        prev = 0
        cur = head
        nxt = link.get(cur, 0)
        steps = 0
        while nxt:
            steps += 1
            if steps > LOOP_CAP:
                raise CaseFailure("the model walked past its cap")
            left_node, right_node = (case.cell, case.cell) if claim == "key_arg_wrong" else (cur, nxt)
            pair = [("key", left_node), ("key", right_node)]
            if claim == "key_call_order_swapped":
                pair.reverse()
            elif claim == "first_key_call_dropped":
                pair = [("key", nxt)]
            elif claim == "second_key_call_dropped":
                pair = [("key", cur)]
            events.extend(pair)
            if claim == "key_arg_wrong":
                left = right = 0
            else:
                left = case.key_map.get(left_node, 0)
                right = case.key_map.get(right_node, 0)
            if claim == "first_key_call_dropped":
                left = right
            elif claim == "second_key_call_dropped":
                right = left
            if claim == "key_answer_cached":
                cached = left if cached is None else cached
                left = cached
            if claim == "sort_direction_flipped":
                moves = signed(left) < signed(right)
            elif claim == "comparison_equal_moves":
                moves = signed(left) >= signed(right)
            elif claim == "comparison_unsigned":
                moves = left > right
            else:
                moves = signed(left) > signed(right)
            if moves:
                swaps += 1
                first = prev == 0
                if first:
                    if claim != "head_cell_not_updated":
                        cell_value = nxt
                elif claim != "prev_link_not_written":
                    link[prev] = nxt
                old = link.get(nxt, 0)
                if claim != "cur_next_not_written":
                    link[cur] = old
                if claim != "moved_next_not_written":
                    link[nxt] = cur
                prev = cur if claim == "prev_set_to_cur_after_swap" else nxt
                cur = nxt if claim == "cur_advanced_after_swap" else cur
                answer = case.cell if first else right
            else:
                prev = cur
                cur = nxt
                answer = right
            nxt = link.get(cur, 0)
        if claim != "restart_when_flag_set" or swaps == 0 or pass_index + 1 >= PASS_CAP:
            break
        head = cell_value
    if claim == "tail_compare_added":
        events.append(("key", cur))
    if claim == "eax_left_as_head_cell":
        answer = case.cell
    elif claim == "eax_zeroed":
        answer = 0
    return events, link, cell_value, answer


def entry_stack():
    """The ESP machine.call starts FUN_0064c0c0 at: a return word and the room."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


CLAIMS = (
    "head_cell_offset_wrong",
    "head_read_from_room",
    "head_call_dropped",
    "key_arg_wrong",
    "link_offset_wrong",
    "sort_direction_flipped",
    "comparison_equal_moves",
    "comparison_unsigned",
    "key_call_order_swapped",
    "first_key_call_dropped",
    "second_key_call_dropped",
    "key_answer_cached",
    "tail_compare_added",
    "prev_link_not_written",
    "head_cell_not_updated",
    "cur_next_not_written",
    "moved_next_not_written",
    "prev_set_to_cur_after_swap",
    "cur_advanced_after_swap",
    "restart_when_flag_set",
    "eax_left_as_head_cell",
    "eax_zeroed",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_not_restored",
    "ebp_not_restored",
    "stack_word_wrong",
)


class World:
    """The rig: the head accessor and the key getter hooked, each call recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(HEAD_GET, self.on_head, 0)
        machine.hook(KEY_GET, self.on_key, 1)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_head(self, machine):
        """FUN_00619f60(room1): the address of the list head, the room in ECX."""
        self.events.append(("head", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.cell

    def on_key(self, machine):
        """FUN_006206b0(node): the scripted key of that node, the node on the stack."""
        node = machine.arg(0)
        self.events.append(("key", node))
        return self.case.key_map.get(node, 0)


def show(events):
    return "[" + ", ".join(f"({name}, {value & MASK:#x})" for name, value in events) + "]"


def verify(machine, world, case, claim=None):
    """One real sort against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_link, want_cell, want_answer = simulate(case, claim)
    answer = machine.call(FUNC, case.room, ecx=case.room, limit=CALL_LIMIT,
                          regs={"ebx": KEEP_EBX, "edi": KEEP_EDI, "esi": KEEP_ESI,
                                "ebp": KEEP_EBP})
    mu = machine.mu
    diffs = []
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    for node in case.nodes:
        got = machine.view("unit", node).room_next
        if got != want_link.get(node, 0):
            diffs.append(f"the link of {node:#x} left at {got:#x}, "
                         f"the model wants {want_link.get(node, 0):#x}")
    got = machine.r32(case.decoy + LINK)
    if got != want_link.get(case.decoy, 0):
        diffs.append(f"the link of {case.decoy:#x} left at {got:#x}, "
                     f"the model wants {want_link.get(case.decoy, 0):#x}")
    got = machine.r32(case.cell)
    if got != want_cell:
        diffs.append(f"the head cell left at {got:#x}, the model wants {want_cell:#x}")
    for name, register, wanted in (("EAX", UC_X86_REG_EAX, want_answer),
                                   ("EBX", UC_X86_REG_EBX, KEEP_EBX),
                                   ("EDX", UC_X86_REG_EDX, 0),
                                   ("ESI", UC_X86_REG_ESI, KEEP_ESI),
                                   ("EDI", UC_X86_REG_EDI, KEEP_EDI),
                                   ("EBP", UC_X86_REG_EBP, KEEP_EBP)):
        got = mu.reg_read(register)
        if claim == name.lower() + "_not_restored":
            wanted = 0
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (ENTRY_BYTES - 4 if claim == "stack_word_wrong" else ENTRY_BYTES)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if answer != want_answer:
        diffs.append(f"the call returned {answer:#x}, the model wants {want_answer:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                             # a chain that splices twice
        Case(machine, keys=(5, 3)),                                 # two nodes, a splice
        Case(machine, keys=(3, 5)),                                 # two nodes, no splice
        Case(machine, keys=(2, 2, 2)),                              # equal keys
        Case(machine, keys=(4, 3, 2, 1)),                           # four nodes in order
        Case(machine, keys=(2, 3, 1)),                              # a splice after a walk
        Case(machine, keys=(1, 5, 3)),                              # a walk, then a low first key
        Case(machine, keys=(0x80000000, 1)),                        # a signed top bit
        Case(machine, keys=(0, -1)),                                # a negative key
        Case(machine, head=1),                                      # an empty head cell
        Case(machine, keys=(7,)),                                   # a single node
    ]


def random_cases(rng, machine, count):
    """Sorts of other lengths, keys and starting orders."""
    cases = []
    for _ in range(count):
        size = rng.randrange(0, 6)
        case = Case(machine, keys=tuple(rng.randrange(0, 9) for _ in range(size)))
        if size:
            order = list(range(size))                     # a shuffled visit, so the chain stays a line
            rng.shuffle(order)
            case.links = {case.nodes[order[i]]: (case.nodes[order[i + 1]] if i + 1 < size else 0)
                          for i in range(size)}
            case.head = case.nodes[order[0]]
            if rng.randrange(4) == 0:
                case.head = 0
        cases.append(case)
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    keys = [case.key_map[node] for node in case.nodes]
    return (f"room {case.room:#x}, cell {case.cell:#x}, head {case.head:#x}, "
            f"{len(case.nodes)} nodes, keys {keys}")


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
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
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
