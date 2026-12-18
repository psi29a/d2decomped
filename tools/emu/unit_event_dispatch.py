#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004dc210: dispatch the unit event list for one match value.

    cd tools/emu && .venv/bin/python unit_event_dispatch.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x4dc210 0x4dc270`, 2026-12-17; collision.md
batch 11) is: fastcall **ECX** the match value, **EDX** the unit, two stack
words, `RET 8`. A null unit or a null event-list head at `[unit+0x90]`
returns 0. Otherwise the list is walked (the `unit_event_add` nodes,
names.tsv): each node whose `+0` word equals the match calls its `+0x14`
callback with **ECX** the match, **EDX** the unit and the two stack words
plus the node's `+0xc`/`+0x10` fields as four stack words (the callback
cleans them, `RET 0x10`); the node's `+0x1c` link is the next. The answer
is the last callback's return, 0 when nothing matched. The list is only
read: no unlink or flag upkeep (contrast `unit_event_remove`). Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4dc210 0x4dc270 /tmp/d.txt

# gaps-runs: 004dc210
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
    "unit_null_test_dropped",
    "match_test_dropped",
    "match_test_inverted",
    "cb_call_dropped",
    "cb_fg_swapped",
    "cb_words_swapped",
    "cb_ecx_wrong",
    "cb_edx_wrong",
    "first_answer_returned",
    "walk_stops_after_first",
    "no_match_answer_answered",
    "match_field_wrong",
)

FUNC = 0x4DC210
NAME = "unit_event_dispatch"
UNIT_SIZE = 0xC0
UNIT_EVENTS = 0x90                                  # the event-list head
NODE_SIZE = 0x20
NODE_ID = 0x0                                       # the word compared with the match
NODE_FIELD0 = 0xC                                   # forwarded as the third stack word
NODE_FIELD1 = 0x10                                  # forwarded as the fourth stack word
NODE_CALLBACK = 0x14                                # the function pointer called
NODE_NEXT = 0x1C                                    # the link to the next node
ARG_BYTES = 8                                       # the two stack words
ENTRY_BYTES = 4 + ARG_BYTES
CB_ARITY = 4                                        # the callback pops four stack words
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Case:
    """One call: the match, the unit, the node rows (id, field0, field1, answer) and the words."""

    def __init__(self, machine, match=7, unit=True, head=True, word0=0xE0, word1=0xF0,
                 nodes=((7, 0xA, 0xB, 0x11111111), (9, 0xC, 0xD, 0x22222222))):
        self.match = match
        self.unit = unit
        self.head = head
        self.word0 = word0
        self.word1 = word1
        self.nodes = tuple(nodes)
        self.unit_ptr = machine.alloc(UNIT_SIZE) if unit else 0

    def arm(self, machine, slots):
        """Seed the unit head; write the node rows chained through +0x1c, each
        callback its own slot from the bounded pool answering its own row's answer."""
        if self.unit:
            machine.mu.mem_write(self.unit_ptr, pattern(UNIT_SIZE))
        if self.unit and self.head:
            nodes = []
            for ident, field0, field1, _answer in self.nodes:
                node = machine.alloc(NODE_SIZE)
                machine.mu.mem_write(node, pattern(NODE_SIZE))
                machine.w32(node + NODE_ID, ident)
                machine.w32(node + NODE_FIELD0, field0)
                machine.w32(node + NODE_FIELD1, field1)
                nodes.append(node)
            for index, (node, (_ident, _field0, _field1, answer)) in enumerate(
                    zip(nodes, self.nodes, strict=True)):
                slot = slots[index]
                machine.slots[slot] = ("hook_event_cb", lambda e, a=answer: (WORLD.on_cb(e, a), CB_ARITY))
                machine.w32(node + NODE_CALLBACK, slot)
            for node, following in zip(nodes, nodes[1:], strict=False):
                machine.w32(node + NODE_NEXT, following)
            if nodes:
                machine.w32(nodes[-1] + NODE_NEXT, 0)
                machine.w32(self.unit_ptr + UNIT_EVENTS, nodes[0])
            else:
                machine.w32(self.unit_ptr + UNIT_EVENTS, 0)
        elif self.unit:
            machine.w32(self.unit_ptr + UNIT_EVENTS, 0)


WORLD = None


def entry_stack():
    """The ESP machine.call starts FUN_004dc210 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


def simulate(case, claim=None):
    """The callback calls one dispatch makes, the answer and ECX/EDX at the return.

    The guard paths leave ECX the match and EDX the unit; the walked list
    ends with ECX 0 (the null link) and EDX the unit. EAX is 0 on the guard
    paths and on a list with no match.
    """
    body = case.unit and case.head and bool(case.nodes)
    if claim == "unit_null_test_dropped":
        body = True
    if not body:
        return [], 0, case.match, case.unit_ptr
    events = []
    answer = 0
    first = None
    matched = 0
    for index, (ident, field0, field1, each) in enumerate(case.nodes):
        hit = ident == case.match
        if claim == "match_test_dropped":
            hit = True
        elif claim == "match_test_inverted":
            hit = ident != case.match
        elif claim == "match_field_wrong":
            hit = field0 == case.match
        if claim == "walk_stops_after_first" and index > 0:
            break
        if hit and claim != "cb_call_dropped":
            cf, cg = (field1, field0) if claim == "cb_fg_swapped" else (field0, field1)
            w0, w1 = (case.word1, case.word0) if claim == "cb_words_swapped" else (case.word0, case.word1)
            ecx = 0 if claim == "cb_ecx_wrong" else case.match
            edx = case.match if claim == "cb_edx_wrong" else case.unit_ptr
            events.append(("cb", ecx, edx, w0, w1, cf, cg))
            matched += 1
            if first is None:
                first = each
            answer = each
    if claim == "first_answer_returned" and matched:
        answer = first
    if claim == "no_match_answer_answered" and not matched and case.nodes:
        answer = case.nodes[0][3]
    return events, answer, 0, case.unit_ptr


class World:
    """The rig: each node callback is its own stub slot answering its own row."""

    def __init__(self, machine):
        global WORLD
        self.machine = machine
        self.events = []
        self.case = None
        self.cb_slots = [emu.STUB + 16 * (len(machine.slots) + index) for index in range(16)]
        WORLD = self

    def reset(self, case):
        self.events = []
        self.case = case
        for slot in self.cb_slots:
            self.machine.slots.pop(slot, None)
        case.arm(self.machine, self.cb_slots)

    def on_cb(self, machine, answer):
        """Record the callback's registers and stack words, answer the node's own."""
        self.events.append(("cb", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return answer


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real dispatch against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_ecx, want_edx = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.word0, case.word1, ecx=case.match, edx=case.unit_ptr,
                          regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP},
                          limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register, want in (("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, EBX_KEEP),
                                 ("ESI", UC_X86_REG_ESI, ESI_KEEP), ("EDI", UC_X86_REG_EDI, EDI_KEEP),
                                 ("ECX", UC_X86_REG_ECX, want_ecx), ("EDX", UC_X86_REG_EDX, want_edx)):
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
        Case(machine),                                                           # 0 a match and a miss
        Case(machine, match=3, nodes=((3, 0x21, 0x22, 0x33333333),
                                      (3, 0x23, 0x24, 0x44444444),
                                      (5, 0x25, 0x26, 0x55555555))),            # 1 three matches in a row
        Case(machine, match=1, nodes=((5, 0x31, 0x32, 0x55555555),)),           # 2 nothing matches
        Case(machine, unit=False),                                               # 3 the null unit
        Case(machine, head=False),                                               # 4 the null head
        Case(machine, match=0, word0=0x99, word1=0x88,
             nodes=((0, 0x41, 0x42, 0x66666666), (1, 0x43, 0x44, 0x77777777))), # 5 the match is 0
        Case(machine, match=7, nodes=((7, 0x51, 0x52, 0x12121212),
                                      (9, 0x53, 0x54, 0x23232323),
                                      (7, 0x55, 0x56, 0x34343434),
                                      (7, 0x57, 0x58, 0x45454545))),            # 6 four nodes, three matches
    ]


def random_cases(rng, machine, count):
    """Matches, units, lists and words of other shapes."""
    cases = []
    for _ in range(count):
        rows = tuple((rng.randrange(0, 4), rng.randrange(0, 1 << 16), rng.randrange(0, 1 << 16),
                      rng.randrange(0, 1 << 32)) for _ in range(rng.randint(0, 4)))
        cases.append(Case(machine,
                          match=rng.randrange(0, 4),
                          unit=rng.randrange(8) != 0,
                          head=rng.randrange(8) != 0,
                          word0=rng.randrange(0, 1 << 32),
                          word1=rng.randrange(0, 1 << 32),
                          nodes=rows))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    rows = ", ".join(f"({r[0]},{r[1]:#x},{r[2]:#x},{r[3]:#x})" for r in case.nodes)
    return (f"match {case.match:#x}, unit {'set' if case.unit else 'null'}, head "
            f"{'set' if case.head else 'null'}, words {case.word0:#x}/{case.word1:#x}, rows [{rows}]")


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
