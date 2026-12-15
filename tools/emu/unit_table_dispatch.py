# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's client unit list sweep, FUN_00463cc0.

Run: cd tools/emu; .venv/bin/python -u unit_table_dispatch.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00463cc0

collision.md's `FUN_00463cc0` entry (lines 3773-3787) describes the sweep
and its callers, units.md:215 gives the hash table layout (table B at 0x7a5270, six types of 0x80 chain heads, a chain
through +0xe4, the type at +0 and the id at +0xc) and unit_client.py covers the
walkers around it. Read from the disassembly (0x463cc0..0x463d6f, 45
instructions) and from the three callees, FUN_00480810, FUN_0046d780 and
FUN_004bdee0, each a plain `RET`. Run by tools/emu/unit_table_dispatch.py
(`--mutation-check`), which hooks those three plus the internal-error trio,
seeds a 128 head array and the client table, then compares the call log, the
halt and the registers with a model. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x463cc0 0x463d70`.

One stack argument, `RET 4`: the array of 128 chain heads. The sweep counts 0
through 0x7f and, for each head, walks the chain it starts, saving the next
link (+0xe4), the id (+0xc) and the type (+0) and calling FUN_00480810 with the
node. It then reads the client table bucket `(type << 7) + (id & 0x7f)` at
0x7a5270 and walks that chain for a node with the same id. A type that differs
takes the internal-error path (line 0x5a, the string at 0x6cc837, exit -1). A
monster (type 1) goes to FUN_0046d780 and an object (type 2) to FUN_004bdee0,
both with the client node in ECX.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_EIP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "slot_count_127",
    "bucket_zero_skipped",
    "next_link_offset_wrong",
    "guid_field_offset_wrong",
    "type_field_offset_wrong",
    "bucket_mask_wrong",
    "type_shift_wrong",
    "index_parts_swapped",
    "table_base_wrong",
    "lookup_first_node",
    "type_check_dropped",
    "unit_check_dropped",
    "unit_check_argument_wrong",
    "unit_check_after_lookup",
    "think_dropped",
    "object_dropped",
    "dispatch_swapped",
    "dispatch_on_list_node",
    "fatal_line_wrong",
    "fatal_file_wrong",
    "fatal_caller_wrong",
    "fatal_report_dropped",
    "fatal_exit_code_wrong",
    "ret_word_wrong",
)

FUNC = 0x463CC0
NAME = "unit_table_dispatch"
TABLE_B = 0x7A5270                                # the client unit table
TABLE_A = 0x7A5E70                                # the server table, for a claim
TABLE_SIZE = 0xC00
BUCKETS = 0x80
NODE_TYPE = 0x0                                   # the type word
NODE_CLASS = 0x4                                  # the next word, for a claim
NODE_ID = 0xC
NODE_ALT_ID = 0x10
NODE_NEXT = 0xE4
NODE_ALT_NEXT = 0xE8
NODE_SIZE = 0x100
UNIT_CHECK = 0x480810                             # FUN_00480810, the frame update
MONSTER_THINK = 0x46D780                          # FUN_0046d780, critters.md "Thinking"
OBJECT_UPDATE = 0x4BDEE0                          # FUN_004bdee0
ASSERT_CALLER = 0x408090                          # returns its caller address
REPORT = 0x408A60                                 # the internal-error report
EXIT = 0x681E09                                   # the process exit
LINE = 0x5A
OTHER_LINE = 0x5B
FILE = 0x6CC837
OTHER_FILE = 0x6DD070
CALLER = 0x463D5A                                  # the return address of the CALL to FUN_00408090 at 0x463d55
OTHER_CALLER = 0x2C2C2C2C
EXIT_CODE = 0xFFFFFFFF
MONSTER = 1
OBJECT = 2
WORD_MASK = 0xFFFFFFFF
ENTRY_BYTES = 8                                   # the return word and the array argument
CALL_LIMIT = 2000000


class CaseFailure(Exception):
    pass


class Halt(Exception):
    """game.exe took the internal-error path."""


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Node:
    """One unit node: the three fields the sweep reads and the spare links."""

    def __init__(self, kind, guid, index):
        self.kind = kind
        self.guid = guid
        self.index = index
        self.next = None
        self.alt_kind = (kind + 1) & WORD_MASK
        self.alt_guid = (guid + 1) & WORD_MASK
        self.alt_next = None
        self.address = 0

    def write(self, machine):
        machine.mu.mem_write(self.address, pattern(NODE_SIZE))
        unit = machine.view("unit", self.address)
        unit.type = self.kind
        unit.id = self.guid
        unit.player_next = self.next.address if self.next else 0
        machine.w32(self.address + NODE_CLASS, self.alt_kind)        # decoy for a wrong-offset read
        machine.w32(self.address + NODE_ALT_ID, self.alt_guid)       # decoy for a wrong-offset read
        machine.w32(self.address + NODE_ALT_NEXT, self.alt_next.address if self.alt_next else 0)


class Case:
    """One sweep: the head array, the client table chains and the spare nodes."""

    def __init__(self, machine, chains=None, heads=(), pending=None):
        chains = dict(chains or {})
        self.nodes = []
        self.chains = {}
        self.pending = None
        self.spares = []
        for order, (index, spec) in enumerate(sorted(chains.items())):
            group = [Node(kind, guid, index) for kind, guid in spec]
            self.nodes += group
            for position, node in enumerate(group):
                node.next = group[position + 1] if position + 1 < len(group) else None
            self.chains[(TABLE_B, index)] = group
            spare = Node(3, 0x70 + order, index)
            self.spares.append(spare)
            self.nodes.append(spare)
            group[0].alt_next = spare
        if pending is not None:
            kind, guid = pending
            node = Node(kind, guid, 0xFF)
            self.nodes.append(node)
            self.pending = (bucket(kind, guid), node)
        self.array = machine.alloc(BUCKETS * 4)
        self.slots = [None] * BUCKETS
        for slot, head in heads:
            if isinstance(head, int):
                group = self.chains.get((TABLE_B, head))
                self.slots[slot] = group[0] if group else None
            else:
                kind, guid = head
                node = Node(kind, guid, 0xFF)
                self.nodes.append(node)
                self.slots[slot] = node

    def arm(self, machine):
        """Seed the node blocks, the client table and the head array."""
        machine.mu.mem_write(TABLE_B, b"\0" * TABLE_SIZE)
        for node in self.nodes:
            node.address = machine.alloc(NODE_SIZE)
        for node in self.nodes:
            node.write(machine)
        for (table, index), group in self.chains.items():
            machine.w32(table + 4 * index, group[0].address)
        machine.mu.mem_write(self.array, b"\0" * (BUCKETS * 4))
        for slot, node in enumerate(self.slots):
            if node:
                machine.w32(self.array + 4 * slot, node.address)

    def lookup(self, node, claim):
        """The client node the sweep finds for one walked node."""
        kind = node.alt_kind if claim == "type_field_offset_wrong" else node.kind
        guid = node.alt_guid if claim == "guid_field_offset_wrong" else node.guid
        if claim == "bucket_mask_wrong":
            index = (kind << 7) | (guid & 0x3F)
        elif claim == "type_shift_wrong":
            index = (kind << 6) | (guid & 0x7F)
        elif claim == "index_parts_swapped":
            index = ((guid & 0x7F) << 7) | kind
        else:
            index = (kind << 7) | (guid & 0x7F)
        table = TABLE_A if claim == "table_base_wrong" else TABLE_B
        group = self.chains.get((table, index), [])
        if table == TABLE_B and self.pending is not None and self.pending[0] == index:
            if claim == "unit_check_after_lookup":
                return None                   # lookup ran before the check hook filled the bucket
            group = [self.pending[1]]
        if claim == "lookup_first_node":
            return group[0] if group else None
        for candidate in group:
            if candidate.guid == guid:
                return candidate
        return None


def simulate(case, claim=None):
    """The calls one sweep makes, and the exit code when it halts."""
    events = []
    last = BUCKETS - 1 if claim == "slot_count_127" else BUCKETS
    for slot in range(BUCKETS):
        if slot == last or (claim == "bucket_zero_skipped" and slot == 0):
            continue
        node = case.slots[slot]
        while node is not None:
            if claim != "unit_check_dropped":
                target = node.next or node if claim == "unit_check_argument_wrong" else node
                check = ("check", target.address)
            else:
                check = None
            found = case.lookup(node, claim)
            dispatch = []
            if found is not None:
                kind = found.alt_kind if claim == "type_field_offset_wrong" else found.kind
                own = node.alt_kind if claim == "type_field_offset_wrong" else node.kind
                if kind != own and claim != "type_check_dropped":
                    if check is not None:
                        events.append(check)
                    line = OTHER_LINE if claim == "fatal_line_wrong" else LINE
                    file_string = OTHER_FILE if claim == "fatal_file_wrong" else FILE
                    caller = OTHER_CALLER if claim == "fatal_caller_wrong" else CALLER
                    events.append(("caller", caller))
                    if claim != "fatal_report_dropped":
                        events.append(("report", file_string, caller, line))
                    code = 0 if claim == "fatal_exit_code_wrong" else EXIT_CODE
                    events.append(("exit", code))
                    return events, code
                target_node = node if claim == "dispatch_on_list_node" else found
                if target_node.kind == MONSTER:
                    name = "object" if claim == "dispatch_swapped" else "think"
                else:
                    name = "think" if claim == "dispatch_swapped" else "object"
                if target_node.kind in (MONSTER, OBJECT):
                    if name == "think" and claim != "think_dropped" or name == "object" and claim != "object_dropped":
                        dispatch.append((name, target_node.address))
            if check is not None:
                events.append(check)
            events += dispatch
            node = node.alt_next if claim == "next_link_offset_wrong" else node.next
    return events, None


def entry_stack():
    """The ESP machine.call starts FUN_00463cc0 at: a return word and the array."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


class World:
    """The rig: the three callees and the internal-error trio hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(UNIT_CHECK, self.on_check, 0)
        machine.hook(MONSTER_THINK, self.on_monster, 0)
        machine.hook(OBJECT_UPDATE, self.on_object, 0)
        machine.hook(ASSERT_CALLER, self.on_caller, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_check(self, machine):
        self.events.append(("check", machine.mu.reg_read(UC_X86_REG_ECX)))
        if self.case.pending is not None:
            index, node = self.case.pending
            machine.w32(TABLE_B + 4 * index, node.address)
        return 0

    def on_monster(self, machine):
        self.events.append(("think", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_object(self, machine):
        self.events.append(("object", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_caller(self, machine):
        ret = machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))
        self.events.append(("caller", ret))
        return ret

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def on_exit(self, machine):
        self.events.append(("exit", machine.arg(0) & WORD_MASK))
        raise Halt()


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & WORD_MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real sweep against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_code = simulate(case, claim)
    diffs = []
    try:
        machine.call(FUNC, case.array, limit=CALL_LIMIT)
        stopped = "ret"
    except Halt:
        stopped = "halt"
    except CaseFailure:
        raise
    mu = machine.mu
    if stopped != ("halt" if want_code is not None else "ret"):
        diffs.append(f"the run stopped {stopped}, the model wants "
                     f"{'halt' if want_code is not None else 'ret'}")
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if stopped == "ret":
        left = mu.reg_read(UC_X86_REG_ESP)
        want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else ENTRY_BYTES)
        if left != want_esp:
            diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
        for name, register in (("EBP", UC_X86_REG_EBP), ("EBX", UC_X86_REG_EBX),
                               ("ESI", UC_X86_REG_ESI), ("EDI", UC_X86_REG_EDI),
                               ("ECX", UC_X86_REG_ECX), ("EAX", UC_X86_REG_EAX)):
            value = mu.reg_read(register)
            want = BUCKETS if name == "EAX" else 0
            if value != want:
                diffs.append(f"{name} left at {value:#x}, the model wants {want:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC and stopped == "ret":
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def bucket(kind, guid):
    """The client table bucket a node of this type and id lands in."""
    return (kind << 7) | (guid & 0x7F)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, chains={bucket(MONSTER, 5): [(MONSTER, 5)]},
             heads=[(0, bucket(MONSTER, 5))]),                    # a monster in the first slot
        Case(machine, chains={bucket(OBJECT, 3): [(OBJECT, 3)]},
             heads=[(BUCKETS - 1, bucket(OBJECT, 3))]),           # an object in the last slot
        Case(machine, chains={bucket(MONSTER, 5): [(MONSTER, 5), (MONSTER, 6)]},
             heads=[(2, bucket(MONSTER, 5))]),                    # a two-node chain
        Case(machine, chains={bucket(MONSTER, 5): [(MONSTER, 99), (MONSTER, 5)]},
             heads=[(3, (MONSTER, 5))]),                          # the match further down the chain
        Case(machine, chains={bucket(MONSTER, 5): [(OBJECT, 5)]},
             heads=[(4, (MONSTER, 5))]),                          # a type mismatch: the error path
        Case(machine, chains={}, heads=[(5, (MONSTER, 7))]),      # an empty bucket
        Case(machine, chains={bucket(0, 5): [(0, 5)]},
             heads=[(6, bucket(0, 5))]),                          # type 0, no dispatch
        Case(machine, chains={bucket(3, 5): [(3, 5)]},
             heads=[(7, bucket(3, 5))]),                          # type 3, no dispatch
        Case(machine, chains={bucket(MONSTER, 5): [(MONSTER, 5)]},
             heads=[(8, (MONSTER, 5))]),                          # the client node lives elsewhere
        Case(machine, chains={bucket(MONSTER, 5): [(MONSTER, 5)],
                              bucket(OBJECT, 6): [(OBJECT, 6)],
                              bucket(3, 7): [(3, 7)]},
             heads=[(9, bucket(MONSTER, 5)), (10, bucket(OBJECT, 6)), (11, bucket(3, 7))]),
        Case(machine, chains={bucket(MONSTER, 0x55): [(MONSTER, 0x55)]},
             heads=[(12, bucket(MONSTER, 0x55))]),                 # an id over the low mask
        Case(machine, heads=[(13, (MONSTER, 5))], pending=(MONSTER, 5)),  # the check hook fills the empty bucket: lookup after check finds it
    ]


def random_cases(rng, machine, count):
    """Sweeps of other head arrays and client chains."""
    cases = []
    for _ in range(count):
        chains = {}
        for index in rng.sample(range(BUCKETS << 1), rng.randrange(0, 4)):
            chains[index] = [(rng.randrange(0, 4), rng.randrange(0, 0x80))
                             for _ in range(rng.randrange(1, 3))]
        heads = []
        for slot in rng.sample(range(BUCKETS), rng.randrange(0, 4)):
            if chains and rng.randrange(2):
                heads.append((slot, rng.choice(sorted(chains))))
            else:
                heads.append((slot, (rng.randrange(0, 4), rng.randrange(0, 0x80))))
        cases.append(Case(machine, chains=chains, heads=heads))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"array {case.array:#x}, {len(case.nodes)} nodes, "
            f"{len(case.chains)} chains, {sum(1 for slot in case.slots if slot)} heads")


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