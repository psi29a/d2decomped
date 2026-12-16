# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's text-box line-list clear, FUN_004fb6a0.

Run: cd tools/emu; .venv/bin/python -u textbox_line_list_clear.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004fb6a0

chatdlg.md:308 reads it as the clear a chat box takes ("for each node, a set
clear flag empties the box"), chatdlg.md:313 and chatdlg.md:324 read it as the
empty of two more boxes, and frontier-ring.md:245 lists it inside
`textbox_destroy` (D2WinTextBox.cpp). frontier-ring.md:34 gives the freeing
convention: `FUN_0040b3c0(line, 0)` frees a block in ECX, and the string the
body loads at 0x6dc840 is `.\\Src\\D2WinTextBox.cpp`. This row adds the reading
from the disassembly and the oracle run. Read from the disassembly (158 bytes,
0x4fb6a0..0x4fb73d) and from `FUN_0040b3c0` (0x40b3c0..0x40b3de, the debug
free, names.tsv row 0040b3c0). Run by `tools/emu/textbox_line_list_clear.py`
(`--mutation-check`), which hooks the free, seeds a control with a type word, a
line list and a decoy node, and reads the call sequence, the control's slots and
the registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x4fb6a0 0x4fb740`.

Fastcall ECX the control, a plain `RET`, and a null control answers 0. The
control's first dword has to be 4 or the body asserts (line 0xde). `[ecx+0x48]`
heads a list of line nodes: five member pointers at `+0`..`+0x10` and the next
node at `+0x1c`. Per node the body frees each member that is set with
`FUN_0040b3c0(member, ".\\Src\\D2WinTextBox.cpp", 0xe7, 0)` and then the node
itself with line 0xe9. The walk ends at a null next, and the body then zeroes
the control's `+0x50`, `+0x48`, `+0x4c`, `+0x54` and `+0x58` and answers 1. An
empty list skips the frees and still zeroes those five words. Re-check with the
same command and the stores at 0x4fb725..0x4fb734.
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

FUNC = 0x4FB6A0                                # the text-box line-list clear
NAME = "textbox_line_list_clear"
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FREE = 0x40B3C0                                # the debug free
CONTROL_TYPE = 0x0                             # the control's type word
LIST_SLOT = 0x48                               # the line-list head
ALT_LIST_SLOT = 0x44                           # the slot a wrong offset would read
NEXT_OFFSET = 0x1C                             # a node's successor
ALT_NEXT_OFFSET = 0x18                         # the offset a wrong read would take
MEMBER_COUNT = 5                               # the member pointers of a node
MEMBER_STRIDE = 0x4                            # the bytes between two members
SIXTH_MEMBER = 0x14                            # the word a six-member read would take
SIXTH_WORD = 0x77                              # the value that word holds
FILE_STRING = 0x6DC840                         # .\Src\D2WinTextBox.cpp
OTHER_FILE = 0x6DD070                          # the file string a wrong read would take
MEMBER_LINE = 0xE7                             # the line of a member free
NODE_LINE = 0xE9                               # the line of the node free
KEEP_EBX = 0x40000011                          # a register the run must restore
KEEP_ESI = 0x60000033                          # a register the run must restore
KEEP_EDI = 0x50000022                          # a register the run must restore
KEEP_EBP = 0x70000044                          # a register the run must restore
CONTROL_SIZE = 0x100                           # the bytes of the control block
NODE_SIZE = 0x40                               # the bytes of a line node
DECOY_SIZE = 0x40                              # the bytes of the decoy node
WORD_SLOT = {0x4C: 0xC1, 0x50: 0xC2, 0x54: 0xC3, 0x58: 0xC4}
CLEARED = (0x50, 0x48, 0x4C, 0x54, 0x58)
MASK = 0xFFFFFFFF
ENTRY_BYTES = 4                                # the bytes of one stack word
CALL_LIMIT = 200000
LOOP_CAP = 4096


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 7 + 3) & 0xFF) for i in range(size))


class Case:
    """One clear: a control, a chain of line nodes and a decoy node."""

    def __init__(self, machine, rows=(), decoy=0, null=False):
        self.null = null
        self.control = 0 if null else machine.alloc(CONTROL_SIZE)
        self.decoy = machine.alloc(DECOY_SIZE) if decoy else 0
        self.rows = [tuple(list(row) + [0] * MEMBER_COUNT)[:MEMBER_COUNT] for row in rows]
        self.nodes = [machine.alloc(NODE_SIZE) for _ in self.rows]
        self.head = self.nodes[0] if self.nodes else 0
        self.decoy_node = self.decoy if decoy else 0
        self.next = {node: (self.nodes[i + 1] if i + 1 < len(self.nodes) else 0)
                     for i, node in enumerate(self.nodes)}

    def arm(self, machine):
        """Write the control and the node chain the way a clear starts."""
        if self.null:
            return
        machine.mu.mem_write(self.control, pattern(CONTROL_SIZE))
        machine.w32(self.control + CONTROL_TYPE, 4)
        machine.w32(self.control + ALT_LIST_SLOT, self.decoy_node)
        machine.w32(self.control + LIST_SLOT, self.head)
        for offset, value in WORD_SLOT.items():
            machine.w32(self.control + offset, value)
        if self.decoy:
            machine.mu.mem_write(self.decoy, pattern(DECOY_SIZE))
            machine.w32(self.decoy, 0x5151)
            machine.w32(self.decoy + NEXT_OFFSET, 0)
        for index, node in enumerate(self.nodes):
            machine.mu.mem_write(node, pattern(NODE_SIZE))
            for step, member in enumerate(self.rows[index]):
                machine.w32(node + step * MEMBER_STRIDE, member)
            machine.w32(node + SIXTH_MEMBER, SIXTH_WORD)
            machine.w32(node + ALT_NEXT_OFFSET, 0)
            machine.w32(node + NEXT_OFFSET, self.next[node])


def member_words(case, node, claim=None):
    """The member words of a node, with the offset and count a claim bends."""
    if node == case.decoy_node:
        raw = bytearray(pattern(DECOY_SIZE))
        raw[0:4] = (0x5151).to_bytes(4, "little")
        row = [int.from_bytes(raw[off:off + MEMBER_STRIDE], "little")
               for off in range(0, MEMBER_COUNT * MEMBER_STRIDE, MEMBER_STRIDE)]
    else:
        row = list(case.rows[case.nodes.index(node)])
    if claim == "member_offset_wrong":
        return row[1:] + [SIXTH_WORD]
    if claim == "member_count_four":
        return row[:MEMBER_COUNT - 1]
    if claim == "member_count_six":
        return row + [SIXTH_WORD]
    return row


def simulate(case, claim=None):
    """The frees, the cleared slots and the answer a clear should leave."""
    if case.null:
        return [], {}, 1 if claim == "null_control_returns_one" else 0
    events = []
    slots = {ALT_LIST_SLOT: case.decoy_node, LIST_SLOT: case.head}
    slots.update(WORD_SLOT)
    head = case.decoy_node if claim == "list_slot_wrong" else case.head
    if claim == "decoy_node_freed":
        events.append(("free", case.decoy, FILE_STRING, MEMBER_LINE, 0))
    if head == 0:
        return events, clear_slots(slots, claim), 1
    node = head
    steps = 0
    while node:
        steps += 1
        if steps > LOOP_CAP:
            raise CaseFailure("the model walked past its cap")
        members = [word for word in member_words(case, node, claim) if word]
        if claim == "zero_member_freed":
            members = members + [0]
        elif claim == "member_free_order_reversed":
            members = list(reversed(members))
        if claim == "node_freed_before_members":
            events.append(("free", node, FILE_STRING, NODE_LINE, 0))
        if claim != "member_free_dropped":
            for member in members:
                line = NODE_LINE if claim == "member_free_line_wrong" else MEMBER_LINE
                file_string = OTHER_FILE if claim == "free_file_wrong" else FILE_STRING
                word = 1 if claim == "free_second_word_wrong" else 0
                events.append(("free", member, file_string, line, word))
        if claim != "node_free_dropped":
            line = MEMBER_LINE if claim == "node_free_line_wrong" else NODE_LINE
            events.append(("free", node, FILE_STRING, line, 0))
        node = 0 if claim == "next_offset_wrong" else case.next.get(node, 0)
        if claim == "walk_stops_at_first":
            break
    answer = 0 if claim == "eax_zero" else 1
    return events, clear_slots(slots, claim), answer


def clear_slots(slots, claim):
    """The control words a clear leaves at zero."""
    out = dict(slots)
    for offset in CLEARED:
        out[offset] = 0
    if claim == "zero_slots_missing":
        out[0x54] = WORD_SLOT[0x54]
    elif claim == "zero_slots_extra":
        out[ALT_LIST_SLOT] = 0
    elif claim == "list_head_not_cleared":
        out[LIST_SLOT] = slots[LIST_SLOT]
    return out


def entry_stack():
    """The ESP machine.call starts FUN_004fb6a0 at: a return word and a stack word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES * 2


CLAIMS = (
    "list_slot_wrong",
    "next_offset_wrong",
    "member_count_four",
    "member_count_six",
    "member_offset_wrong",
    "zero_member_freed",
    "member_free_dropped",
    "member_free_order_reversed",
    "node_free_dropped",
    "node_free_line_wrong",
    "member_free_line_wrong",
    "node_freed_before_members",
    "free_file_wrong",
    "free_second_word_wrong",
    "walk_stops_at_first",
    "zero_slots_missing",
    "zero_slots_extra",
    "list_head_not_cleared",
    "decoy_node_freed",
    "eax_zero",
    "ebx_not_restored",
    "esi_not_restored",
    "edi_not_restored",
    "edx_not_the_file",
    "null_control_returns_one",
    "stack_word_wrong",
)


class World:
    """The rig: the debug free hooked, each call recorded with its arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(FREE, self.on_free, 2)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_free(self, machine):
        """FUN_0040b3c0(block, file, line, 0): release that block."""
        self.events.append(("free", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1)))
        return 1


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real clear against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_slots, want_answer = simulate(case, claim)
    answer = machine.call(FUNC, case.control, ecx=case.control, limit=CALL_LIMIT,
                          regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI,
                                "ebp": KEEP_EBP})
    mu = machine.mu
    diffs = []
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if not case.null:
        for offset, value in sorted(want_slots.items()):
            got = machine.r32(case.control + offset)
            if got != value:
                diffs.append(f"the word at +{offset:#x} left at {got:#x}, "
                             f"the model wants {value:#x}")
    tail = FILE_STRING if world.events else 0
    if claim == "edx_not_the_file":
        tail = 0
    for name, register, wanted in (("EAX", UC_X86_REG_EAX, want_answer),
                                   ("EBX", UC_X86_REG_EBX, KEEP_EBX),
                                   ("EDX", UC_X86_REG_EDX, tail),
                                   ("ESI", UC_X86_REG_ESI, KEEP_ESI),
                                   ("EDI", UC_X86_REG_EDI, KEEP_EDI),
                                   ("EBP", UC_X86_REG_EBP, KEEP_EBP)):
        got = mu.reg_read(register)
        if claim == name.lower() + "_not_restored":
            wanted = 0
        if got != wanted:
            diffs.append(f"{name} left at {got:#x}, the model wants {wanted:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (0 if claim == "stack_word_wrong" else ENTRY_BYTES)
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
        Case(machine, rows=((0x100, 0x200, 0), (0, 0x300, 0x400))),     # two nodes, a member absent
        Case(machine, rows=((0x100,),)),                                # a single member
        Case(machine, decoy=1),                                          # an empty list, a decoy
        Case(machine, null=True),                                       # a null control
        Case(machine, rows=tuple((0x100, 0x200, 0x300, 0x400, 0x500) for _ in range(3))),
        Case(machine, decoy=1),                                         # the slot the wrong offset reads
        Case(machine, rows=tuple((0x100 + 0x100 * i,) for i in range(4)), decoy=1),
    ]


def random_cases(rng, machine, count):
    """Clears of other chain lengths and member sets."""
    cases = []
    for _ in range(count):
        size = rng.randrange(0, 5)
        rows = tuple(tuple(rng.choice((0, 0x100, 0x200, 0x300, 0x400, 0x500))
                           for _ in range(rng.randrange(1, 6))) for _ in range(size))
        cases.append(Case(machine, rows=rows, decoy=1 if rng.randrange(3) == 0 else 0,
                          null=rng.randrange(8) == 0))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    if case.null:
        return "a null control"
    return (f"control {case.control:#x}, head {case.head:#x}, decoy {case.decoy_node:#x}, "
            f"{len(case.nodes)} nodes, {len(case.rows)} member rows")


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
