# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's unit event list teardown, FUN_005c0a90.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u unitevent_free_all_events.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 005c0a90

FUN_005c0a90 (UNITEVENT_FreeAllEvents, combat.md:515) is a fastcall teardown:
ECX the game, EDX the unit.  A null unit returns at once.  Otherwise it walks the
singly-linked list at the unit's +0x90 — the next node at the node's +0x1c, read
before the free — calling FUN_0040b480 (the allocator's free: the pool in ECX,
taken from the game's +0x1c, the node in EDX, and `.\\UNIT\\SUnitEvent.cpp`, line
0x3d and 0 on the stack) once per node, then stores 0 at the unit's +0x90.  An
empty list skips the walk and still clears the head.  The only caller is
FUN_00555600 at 0x555733, FreeServerUnit.

The oracle hooks that free with a recording stand-in, so nothing is really
released, and fills a game block, a unit block and one block per node with a
sentinel.  Each case checks the event log — the pool, the node, the file, the
line and the flag of every free, in order — the head word after the call, every
node block byte for byte, the three callee-saved registers and the ESP the `RET`
leaves.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5C0A90
FREE = 0x40B480                      # the allocator's free: pool ECX, node EDX, three stack words
FREE_STACK = 3                       # its RET 0xc pops those three words
POOL_OFF = 0x1C                      # game +0x1c: the memory pool
HEAD_OFF = 0x90                      # unit +0x90: the event list head
NEXT_OFF = 0x1C                      # node +0x1c: the next node
DECOY_OFF = 0x20                     # the word behind it, the offset a mutant reads
UNIT_SIZE = 0x98                     # the unit block, covering +0x90
GAME_SIZE = 0x98                     # the game block, covering +0x1c and +0x90
NODE_SIZE = 0x28                     # a node block, covering +0x1c and +0x20
FILE_STR = 0x6E2FFC                  # ".\UNIT\SUnitEvent.cpp", DumpBytes on 2026-12-14
FILE_FAKE = 0x6E3020                 # ".\SKILLS\SkillNec.cpp", a mutant value
LINE = 0x3D                          # the line the free carries
LINE_FAKE = 0x3E                     # a line further on, a mutant value
FLAG = 0                             # the third stack word
FILL = 0x5A                          # the sentinel byte the blocks start as
POOL = 0x11223344                    # the pool pointer the game's +0x1c holds
UNIT_WORD = 0x55667788               # a different word at the unit's +0x1c


class CaseFailure(Exception):
    pass


class Node:
    """One list node: its block, the next pointer it holds and a decoy word."""

    def __init__(self, address):
        self.address = address
        self.next_at = 0
        self.decoy = 0


class Case:
    """One call: whether a unit is passed and the two chains the blocks can hold."""

    def __init__(self, with_unit, nodes, other, decoy_step):
        self.with_unit = with_unit
        self.nodes = nodes           # the list at the unit's +0x90
        self.other = other           # a second chain, for the wrong-block mutants
        self.decoy_step = decoy_step
        self.unit_block = None
        self.images = []


class World:
    """The rig: a recording stand-in for the allocator's free."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(FREE, self._free, FREE_STACK)

    def _free(self, machine):
        self.events.append(("free", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF,
                            machine.arg(2) & 0xFFFFFFFF))
        return 0


def entry_stack():
    """The ESP machine.call starts FUN_005c0a90 at: the return word, no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def fill_block(world, size):
    block = world.machine.alloc(size)
    world.machine.mu.mem_write(block, bytes([FILL]) * size)
    return block


def make_nodes(world, count, decoy_step):
    """A chain of `count` nodes; a decoy points `decoy_step` nodes ahead, 0 past the end."""
    nodes = [Node(fill_block(world, NODE_SIZE)) for _ in range(count)]
    for i, node in enumerate(nodes):
        node.next_at = nodes[i + 1].address if i + 1 < count else 0
        ahead = i + decoy_step
        node.decoy = nodes[ahead].address if decoy_step and ahead < count else 0
    return nodes


def write_case(world, case):
    """The blocks for a case, with every node's bytes before the call for the comparison."""
    case.images = []
    if not case.with_unit:
        case.unit_block = None
        return
    case.unit_block = fill_block(world, UNIT_SIZE)
    world.machine.w32(case.unit_block + POOL_OFF, UNIT_WORD)
    world.machine.w32(case.unit_block + HEAD_OFF, case.nodes[0].address if case.nodes else 0)
    world.machine.w32(world.game + POOL_OFF, POOL)
    world.machine.w32(world.game + HEAD_OFF, case.other[0].address if case.other else 0)
    for node in case.nodes + case.other:
        world.machine.w32(node.address + NEXT_OFF, node.next_at)
        world.machine.w32(node.address + DECOY_OFF, node.decoy)
        case.images.append((node.address, world.machine.read(node.address, NODE_SIZE)))


def walk(nodes, claim=None):
    """The nodes a walk reaches, with the two offsets and the one-step stop a claim bends."""
    reached = []
    if not nodes:
        return reached
    node = nodes[0]
    while node is not None and len(reached) <= len(nodes):
        reached.append(node)
        if claim == "loop_stops_after_the_first":
            break
        want = node.decoy if claim == "next_offset_is_twenty" else node.next_at
        node = next((n for n in nodes if n.address == want), None)
    return reached


def model(case, claim=None):
    """(events, the head is cleared) after the call, from the case alone."""
    if not case.with_unit:
        return [], False
    nodes = case.other if claim == "head_read_from_the_game" else case.nodes
    pool = UNIT_WORD if claim == "pool_read_from_the_unit" else POOL
    line = LINE_FAKE if claim == "free_line_wrong" else LINE
    file_str = FILE_FAKE if claim == "free_file_wrong" else FILE_STR
    flag = 1 if claim == "free_flag_wrong" else FLAG
    events = []
    if not nodes:
        if claim == "empty_list_frees_once":
            events.append(("free", pool, 0, file_str, line, flag))
    else:
        reached = walk(nodes, claim)
        for index, node in enumerate(reached):
            block = (reached[index + 1].address if index + 1 < len(reached) else 0) \
                if claim == "free_takes_the_next_node" else node.address
            events.append(("free", pool, block, file_str, line, flag))
    return events, claim != "head_not_cleared"


CLAIMS = (
    "head_read_from_the_game",
    "pool_read_from_the_unit",
    "empty_list_frees_once",
    "loop_stops_after_the_first",
    "next_offset_is_twenty",
    "free_takes_the_next_node",
    "free_line_wrong",
    "free_file_wrong",
    "free_flag_wrong",
    "head_not_cleared",
)


def fixed_cases(world):
    """(name, Case): a null unit, an empty list, chains of one, three and five, a decoy chain."""
    return [
        ("null_unit", Case(False, [], [], 0)),
        ("empty_list", Case(True, [], [], 0)),
        ("one_node", Case(True, make_nodes(world, 1, 0), make_nodes(world, 2, 0), 0)),
        ("three_nodes", Case(True, make_nodes(world, 3, 0), make_nodes(world, 2, 0), 0)),
        ("five_nodes", Case(True, make_nodes(world, 5, 0), make_nodes(world, 1, 0), 0)),
        ("decoys_skip_ahead", Case(True, make_nodes(world, 4, 2), make_nodes(world, 1, 0), 2)),
    ]


def random_cases(world, rng, count):
    cases = []
    for _ in range(count):
        if rng.random() < 0.2:
            cases.append(("random", Case(False, [], [], 0)))
            continue
        step = rng.choice((0, 0, 2))
        chain = make_nodes(world, rng.randrange(0, 6), step)
        cases.append(("random", Case(True, chain, make_nodes(world, rng.randrange(1, 3), 0), step)))
    return cases


def describe(case):
    return (f"unit={'null' if not case.with_unit else 'set'} "
            f"nodes={[n.address for n in case.nodes]}")


class AbiFailure(CaseFailure):
    """The call itself went wrong (stack, registers or return): not a model mismatch."""


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.events = []
    world.game = fill_block(world, GAME_SIZE)
    write_case(world, case)
    sp = entry_stack()
    machine.call(ADDR, ecx=world.game, edx=0 if not case.with_unit else case.unit_block,
                 limit=400, regs={"ebx": 0x5150, "esi": 0x8182, "edi": 0x9192})
    want_events, want_cleared = model(case, claim)
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the frees saw {got}, the model wants {want_events}")
    if case.unit_block is not None:
        head = machine.r32(case.unit_block + HEAD_OFF)
        if (head == 0) != want_cleared:
            raise CaseFailure(f"{describe(case)}: the head is {head:#x}, the model says "
                              f"{'cleared' if want_cleared else 'left alone'}")
        for address, image in case.images:
            if machine.read(address, NODE_SIZE) != image:
                raise CaseFailure(f"{describe(case)}: the node at {address:#x} changed")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        raise AbiFailure(f"{describe(case)}: ESP left at {left:#x}, the model wants {sp + 4:#x}")
    for register, want in ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_ESI, 0x8182),
                           (UC_X86_REG_EDI, 0x9192)):
        if machine.mu.reg_read(register) != want:
            raise AbiFailure(f"{describe(case)}: register {register:#x} moved")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise AbiFailure(f"{describe(case)}: the run stopped at "
                         f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="the unit event list teardown")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases(world)
    cases += random_cases(world, rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_005c0a90 unitevent_free_all_events")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except AbiFailure as err:
                    raise SystemExit(f"mutant {claim} replay broke the ABI: {err}") from None
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_005c0a90.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()