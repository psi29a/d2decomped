# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's inactive-list node lookup, FUN_00541d20.

Run: cd tools/emu; .venv/bin/python -u inactive_node_find_or_add.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00541d20

collision.md:3258 describes the per-act inactive lists (`pGame->pInactiveUnitList[5]`,
nodes keyed by a room's tile x and y) and collision.md:5062 names the pool at
game+0x1c; names.tsv:38 gives `FUN_0040b430` as `alloc_checked(file, line, flag)`
and names.tsv:3075 names `FUN_006427f0` as the act index the callers pass. Read
from the disassembly (0x541d20..0x541dce, capstone over the section bytes, since
`lea ebx,[ebx]` at 0x541d3a is a real no-op) and from the caller FUN_00541de0,
which sets EBX the room x and pushes the game, the act, the room y and the
insert flag. Run by tools/emu/inactive_node_find_or_add.py (`--mutation-check`),
which hooks the allocator, seeds a game block with a chain of nodes and compares
the call log, the answer, the written words and the registers with a model.
Re-check with `"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x541d20 0x541dd0`.

**EBX** the x key; four stack arguments (the game, the act index, the y key
and the insert flag) popped by the routine's `RET 0x10`. The list head is the
dword at `game + 0xd8 + 4 * act`. The walk saves the previous node, stops when
the x key is above the node's x, and matches on x then y. With the flag clear it
answers the found node (the `neg`/`sbb`/`and` idiom) or 0. With the flag set a
match answers that node; otherwise `alloc_checked` runs on the pool at
`game + 0x1c` with 0x18 bytes, the string at 0x6e0bc8 and line 0x424, the new
node takes the two keys, three zero words and the node it replaces as its next
link, goes at the head when there is no previous node and after it otherwise,
and is the answer.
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
    "x_field_offset_wrong",
    "y_field_offset_wrong",
    "keys_swapped",
    "exit_condition_dropped",
    "next_link_offset_wrong",
    "previous_dropped",
    "found_flag_dropped",
    "insert_flag_test_inverted",
    "insert_on_match",
    "alloc_dropped",
    "alloc_size_wrong",
    "alloc_file_wrong",
    "alloc_line_wrong",
    "alloc_flag_wrong",
    "alloc_pool_wrong",
    "node_x_wrong",
    "node_y_wrong",
    "node_clears_missing",
    "node_next_wrong",
    "head_store_dropped",
    "link_after_previous_dropped",
    "answer_is_old_head",
    "answer_is_flag",
    "ret_word_wrong",
)

FUNC = 0x541D20
NAME = "inactive_node_find_or_add"
LIST_FIELD = 0xD8                               # the per-act list heads
POOL_FIELD = 0x1C                               # the allocation pool
NODE_X = 0x0
NODE_Y = 0x4
NODE_NEXT = 0x14
NODE_FIELD_OFFSETS = {"zero_08": 0x8, "zero_0c": 0xC, "zero_10": 0x10}
NODE_SIZE = 0x18
ALLOC = 0x40B430                                # FUN_0040b430, alloc_checked
FILE = 0x6E0BC8                                 # ".\UNIT\SUnitInactive.cpp"
OTHER_FILE = 0x6DD070                           # another file string
LINE = 0x424
OTHER_LINE = 0x425
GAME_SIZE = 0x100
WORD_MASK = 0xFFFFFFFF
ARG_BYTES = 4 * 4                               # four stack words
ENTRY_BYTES = 4 + ARG_BYTES                     # the return word and the words
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Node:
    """One inactive-list node: the two keys and the next link."""

    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.next = None
        self.alt_x = x + 1
        self.alt_y = y + 1
        self.decoy_link = None            # the word below the link stays 0
        self.address = 0

    def write(self, machine):
        machine.mu.mem_write(self.address, pattern(NODE_SIZE))
        machine.w32(self.address + NODE_X, self.x)
        machine.w32(self.address + NODE_Y, self.y)
        machine.w32(self.address + NODE_NEXT - 4, 0)
        machine.w32(self.address + NODE_NEXT, self.next.address if self.next else 0)


class Case:
    """One lookup: the game block, its chain and the keys."""

    def __init__(self, machine, x=3, y=5, act=1, flag=0, chain=(), block=None):
        self.x = x
        self.y = y
        self.act = act
        self.flag = flag
        self.game = machine.alloc(GAME_SIZE)
        self.pool = machine.alloc(0x40)
        self.nodes = [Node(*pair) for pair in chain]
        for position, node in enumerate(self.nodes):
            node.next = self.nodes[position + 1] if position + 1 < len(self.nodes) else None
        self.block = machine.alloc(NODE_SIZE) if block is None else block

    def arm(self, machine):
        """Seed the game block, the pool word and the chain."""
        for node in self.nodes:
            node.address = machine.alloc(NODE_SIZE)
        machine.mu.mem_write(self.game, pattern(GAME_SIZE))
        machine.w32(self.game + POOL_FIELD, self.pool)
        machine.w32(self.game + LIST_FIELD + 4 * self.act, self.old_head)
        for node in self.nodes:
            node.write(machine)
        machine.mu.mem_write(self.block, pattern(NODE_SIZE))

    @property
    def old_head(self):
        """The list word the lookup starts from."""
        return self.nodes[0].address if self.nodes else 0


def simulate(case, claim=None):
    """The calls one lookup makes, the words it writes and the answer."""
    events = []
    previous = None
    node = case.nodes[0] if case.nodes else None
    found = False
    while node is not None:
        kind = node.x
        if claim == "x_field_offset_wrong":
            kind = node.alt_x
        elif claim == "keys_swapped":
            kind = node.y
        value = node.y
        if claim == "y_field_offset_wrong":
            value = node.alt_y
        elif claim == "keys_swapped":
            value = node.x
        if kind == case.x:
            if value == case.y:
                found = claim != "found_flag_dropped"
                break
            if case.x > kind and claim != "exit_condition_dropped":
                break
        elif case.x > kind and claim != "exit_condition_dropped":
            break
        if claim != "previous_dropped":
            previous = node
        node = node.decoy_link if claim == "next_link_offset_wrong" else node.next
    flag = case.flag
    if claim == "insert_flag_test_inverted":
        flag = 0 if flag else 1
    if not flag:
        answer = node.address if found else 0
        if claim == "answer_is_flag":
            answer = 1 if found else 0
        return events, None, answer, None
    if found and claim != "insert_on_match":
        return events, None, node.address, None
    if claim != "alloc_dropped":
        pool = 0 if claim == "alloc_pool_wrong" else case.pool
        size = NODE_SIZE - 4 if claim == "alloc_size_wrong" else NODE_SIZE
        file_string = OTHER_FILE if claim == "alloc_file_wrong" else FILE
        line = OTHER_LINE if claim == "alloc_line_wrong" else LINE
        alloc_flag = 1 if claim == "alloc_flag_wrong" else 0
        events.append(("alloc", pool, size, file_string, line, alloc_flag))
    written_x = case.y if claim == "node_x_wrong" else case.x
    written_y = case.x if claim == "node_y_wrong" else case.y
    link = 0 if claim == "node_next_wrong" else (node.address if node else 0)
    if previous is None:
        head = case.old_head if claim == "head_store_dropped" else case.block
    else:
        head = case.old_head
    answer = head if claim == "answer_is_old_head" else case.block
    cleared = claim != "node_clears_missing"
    return events, (head, written_x, written_y, link, cleared), answer, previous


def entry_stack():
    """The ESP machine.call starts FUN_00541d20 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


class World:
    """The rig: the allocator hooked, every call logged."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(ALLOC, self.on_alloc, 3)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_alloc(self, machine):
        self.events.append(("alloc", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case.block


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & WORD_MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real lookup against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_words, want_answer, previous = simulate(case, claim)
    diffs = []
    before_game = bytes(machine.read(case.game, GAME_SIZE))
    before_nodes = [bytes(machine.read(node.address, NODE_SIZE)) for node in case.nodes]
    before_block = bytes(machine.read(case.block, NODE_SIZE))
    answer = machine.call(FUNC, case.game, case.act, case.y, case.flag, ecx=case.x,
                          regs={"ebx": case.x}, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & WORD_MASK:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & WORD_MASK:#x}")
    if want_words is not None:
        head = machine.r32(case.game + LIST_FIELD + 4 * case.act)
        if head != want_words[0] & WORD_MASK:
            diffs.append(f"the list word left at {head:#x}, the model wants {want_words[0] & WORD_MASK:#x}")
        for name, offset, want in (("x", NODE_X, want_words[1]), ("y", NODE_Y, want_words[2]),
                                   ("next", NODE_NEXT, want_words[3])):
            got = machine.r32(case.block + offset)
            if got != want & WORD_MASK:
                diffs.append(f"the new node's {name} left at {got:#x}, the model wants {want & WORD_MASK:#x}")
        for offset in (0x8, 0xC, 0x10):
            got = machine.r32(case.block + offset)
            want = 0 if want_words[4] else int.from_bytes(pattern(NODE_SIZE)[offset:offset + 4], "little")
            if got != want:
                diffs.append(f"the new node's word at {offset:#x} left at {got:#x}, "
                             f"the model wants {want:#x}")
    if previous is not None:
        link = machine.r32(previous.address + NODE_NEXT)
        want = 0 if claim == "link_after_previous_dropped" else case.block & WORD_MASK
        if link != want:
            diffs.append(f"the previous next left at {link:#x}, the model wants {want:#x}")
    if claim is None:
        after_game = bytes(machine.read(case.game, GAME_SIZE))
        after_block = bytes(machine.read(case.block, NODE_SIZE))
        if want_words is None:
            if after_game != before_game:
                diffs.append("a lookup without insert changed the game block")
            for existing, before in zip(case.nodes, before_nodes, strict=True):
                if bytes(machine.read(existing.address, NODE_SIZE)) != before:
                    diffs.append(f"a lookup without insert changed node 0x{existing.address:x}")
            if after_block != before_block:
                diffs.append("a lookup without insert changed the unused node block")
        else:
            head_off = LIST_FIELD + 4 * case.act
            changed = [i for i in range(GAME_SIZE)
                       if before_game[i] != after_game[i] and not (head_off <= i < head_off + 4)]
            if changed:
                diffs.append(f"the insert changed game bytes outside the act head: {changed[:8]}")
            for existing, before in zip(case.nodes, before_nodes, strict=True):
                after = bytes(machine.read(existing.address, NODE_SIZE))
                if existing is previous:
                    changed = [i for i in range(NODE_SIZE)
                               if before[i] != after[i] and not (NODE_NEXT <= i < NODE_NEXT + 4)]
                    if changed:
                        diffs.append(f"the previous node changed outside its next link: {changed[:8]}")
                elif after != before:
                    diffs.append(f"the insert changed an existing node at 0x{existing.address:x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else ENTRY_BYTES)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, case.x),
                                 ("ESI", UC_X86_REG_ESI, 0), ("EDI", UC_X86_REG_EDI, 0)):
        got = mu.reg_read(register)
        if got != want & WORD_MASK:
            diffs.append(f"{name} left at {got:#x}, the model wants {want & WORD_MASK:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                   # an empty list, a lookup
        Case(machine, chain=[(3, 5)]),                                   # the one node matches
        Case(machine, chain=[(4, 5), (3, 5)]),                           # the match behind a larger key
        Case(machine, chain=[(9, 1), (8, 2)]),                           # no match, the walk runs off
        Case(machine, chain=[(1, 1), (3, 5), (7, 9)]),                   # the walk stops at the first key under
        Case(machine, chain=[(7, 9), (3, 5), (1, 1)]),                   # a match further down
        Case(machine, flag=1),                                           # an empty list, an insert
        Case(machine, flag=1, chain=[(9, 1), (8, 2)]),                   # an insert past the chain
        Case(machine, flag=1, chain=[(3, 5)]),                           # a match with the flag set
        Case(machine, flag=1, chain=[(3, 6)]),                           # the y key differs
        Case(machine, act=4, chain=[(3, 5)]),                            # another act's list
        Case(machine, flag=1, chain=[(1, 1), (2, 2), (3, 5)]),           # an insert in front of the head
    ]


def random_cases(rng, machine, count):
    """Lookups of other keys, chains and flags."""
    cases = []
    for _ in range(count):
        length = rng.randrange(0, 5)
        start = rng.randrange(1, 12)
        chain = [(start + 2 * (length - 1 - step), rng.randrange(0, 8)) for step in range(length)]
        cases.append(Case(machine,
                          x=rng.randrange(0, 14),
                          y=rng.randrange(0, 8),
                          act=rng.randrange(0, 5),
                          flag=rng.randrange(2),
                          chain=chain))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"x {case.x}, y {case.y}, act {case.act}, flag {case.flag}, "
            f"chain {[(node.x, node.y) for node in case.nodes]}")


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