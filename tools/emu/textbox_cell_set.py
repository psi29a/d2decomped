# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004fb790 (textbox_cell_set), the type-4 text box cell setter.

    cd tools/emu && .venv/bin/python textbox_cell_set.py --exe <game.exe> --mutation-check

# gaps-runs: 004fb790

ECX a control, EDX the wide text; stack line and column (`ret 8`). The
control must exist (fatal 0x1f9) and be kind 4 (0x1fa); the column must stay
below +0x64 signed, so a negative column passes and its store lands under the
node (0x1fb otherwise). The text is copied into a zeroed 0x400-word stack
buffer — vector_ctor_iterator runs the `mov word ptr [ecx], 0; ret` filler at
LAB_0042f530 — then box+0x48's chain is walked `line` times through +0x1c;
the +0x54 count field is never read, and a null anywhere answers 1 with
nothing stored. The cell at [node + column*4] must be empty (0x20f) and takes
the copy in a fresh D2Alloc block of length x 2 + 2 bytes, the allocation's
file name being the string at 0x6dc840 ("\\\\Src\\D2WinTextBox.cpp") with the
line argument 0x210 left by the two dead pushes before FUN_00526800. Returns
1. Callers FUN_004fcd40 and FUN_004fcd90 (frontend-text-box.md).

The callees are recorded stand-ins: the constructor only zero-fills, D2Alloc
answers this run's pre-planted cell block so the model can predict addresses,
and every word of the node arena is compared afterwards, so where a store
lands is checked as directly as what it stores. Checks game.exe only: d2d
keeps its own text box (frontend-text-box.md).
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "null_box_line",
    "wrong_type_line",
    "column_bound_off_by_one",
    "negative_column_fatal",
    "walk_uses_count",
    "short_walk_wraps",
    "alloc_size_off_by_nul",
    "alloc_line_wrong",
    "cell_overwrite_allowed",
    "store_slot_offset_wrong",
    "copy_direction_swapped",
    "ctor_count_wrong",
    "esi_clobbered",
    "edi_clobbered",
)

FUNC = 0x4FB790
NAME = "textbox_cell_set"
CTOR = 0x403040                    # vector_ctor_iterator(dest, elem, count, filler; ret 0x10)
WIDE_COPY = 0x5267E0               # (ECX dest, EDX source): copies the word string with its NUL
WIDE_LENGTH = 0x526800             # (ECX): the words before the NUL; bare ret
ALLOC = 0x40B380                   # D2Alloc: ECX a size, EDX a file name, stack line + flag (ret 8)
ASSERT_CALLER = 0x408090           # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60            # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09            # ends emulation for real via Fatal below
NULL_BOX_LINE = 0x1F9              # the control was null
WRONG_TYPE_LINE = 0x1FA            # the control was not kind 4
COLUMN_LINE = 0x1FB                # the column reached +0x64, the column count
CELL_USED_LINE = 0x20F             # the cell already held a string
ALLOC_LINE = 0x210                 # this frame's own D2Alloc line argument
ERROR_FILE = 0x6CC837              # the empty string the report reads
ASSERT_ANSWER = 0x1A1A1A1A         # what the assert hook hands back to the report
ALLOC_FILE = 0x6DC840              # ".\\Src\\D2WinTextBox.cpp", the D2Alloc file name
BUFFER_UNITS = 0x400               # the stack buffer holds 0x400 words
CELL_SLOTS = 5                     # five cell pointers per line node, +0..+0x10
NODE_STRIDE = 0x30                 # one node's share of the arena
NODE_GAP = 0x10                    # zero words ahead of every node, so negative columns land there
FIRST_LINE_FIELD = 0x48            # the chain head of the control
COUNT_FIELD = 0x54                 # the line count — this function never reads it
COLUMN_COUNT_FIELD = 0x64          # the bound a column must stay below, signed
NEXT_OFFSET = 0x1C                 # each node's next link
USED_CELL = 0xFACEF00D             # an occupied cell's planted value
SENTINEL_SI = 0xE51E51E5           # ESI and EDI are pushed at entry and restored on every path
SENTINEL_DI = 0xD1D1D1D1


def label_for(address, names):
    """The planted buffers become names; anything else stays an address."""
    if address in names:
        return names[address]
    return f"{address & 0xFFFFFFFF:#x}"


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


def base():
    """The stack top machine.call starts at; two stack arguments sit above it.

    RET_MAGIC lands at base() - 12, PUSH EBP puts EBP at base() - 16 and the
    0x400-word buffer at EBP - 0x800.
    """
    return emu.STACK + emu.STACK_SIZE - 0x1000


def wcstr(machine, address):
    """A zero-terminated word string as a Python str."""
    words = []
    while True:
        word = machine.r16(address + 2 * len(words))
        if word == 0:
            return "".join(chr(value) for value in words)
        words.append(word)


def write_wide(machine, address, text):
    """Plant a wide string with its NUL."""
    data = bytearray()
    for character in text:
        word = ord(character) & 0xFFFF
        data.extend((word & 0xFF, word >> 8))
    data.extend((0, 0))
    machine.mu.mem_write(address, bytes(data))


class Rig:
    """Every callee recorded; the constructor zero-fills and D2Alloc answers a planted block."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.names = {}            # address -> label of the planted buffers
        self.ptrs = {}             # the case's planted addresses
        self.case = None           # the case being verified
        machine.hook(CTOR, self.on_ctor, 4)
        machine.hook(WIDE_COPY, self.on_copy, 0)
        machine.hook(WIDE_LENGTH, self.on_length, 0)
        machine.hook(ALLOC, self.on_alloc, 2)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def on_ctor(self, machine):
        destination = machine.arg(0)
        element = machine.arg(1)
        count = machine.arg(2)
        machine.mu.mem_write(destination, bytes(element * count))   # LAB_0042f530 writes zero words
        self.events.append(("ctor", destination, element, count))
        return 0

    def on_copy(self, machine):
        destination = machine.mu.reg_read(UC_X86_REG_ECX)
        source = machine.mu.reg_read(UC_X86_REG_EDX)
        text = wcstr(machine, source)
        data = bytearray()
        for character in text:
            word = ord(character) & 0xFFFF
            data.extend((word & 0xFF, word >> 8))
        data.extend((0, 0))
        machine.mu.mem_write(destination, bytes(data))
        self.events.append(("copy", destination, source))
        return 0

    def on_length(self, machine):
        return len(wcstr(machine, machine.mu.reg_read(UC_X86_REG_ECX)))

    def on_alloc(self, machine):
        size = machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        file_name = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("alloc", size, label_for(file_name, self.names),
                            machine.arg(0), machine.arg(1)))
        return self.ptrs["cell"]      # the run's pre-planted cell block

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_error(self, machine):
        self.events.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        value = machine.arg(0)
        if value >= 0x80000000:
            value -= 1 << 32                        # the only code seen: -1
        self.events.append(("exit", value))
        raise Fatal(value)


class Case:
    """One run: a planted control (or none), its chain, and the arguments."""

    def __init__(self, box_type=4, count_field=0, column_count=3, node_count=3,
                 line=1, column=1, text="cell", occupied=()):
        self.box_type = box_type      # None for the null-control case
        self.count_field = count_field
        self.column_count = column_count
        self.node_count = node_count
        self.line = line
        self.column = column
        self.text = text
        self.occupied = set(occupied)  # (node index, cell slot) pairs that hold a string
        self.nodes = []               # node addresses, filled by arm()
        self.planted = {}             # every arena word and its value before the run
        self.scan = []                # the addresses verify() compares afterwards

    def arm(self, machine, rig):
        """Plant the control and its chain; return every address."""
        self.nodes = []             # a case can arm more than once (the mutation loop reuses it)
        text_address = machine.alloc(0x40)
        write_wide(machine, text_address, self.text)
        cell_block = machine.alloc(0x40)
        ptrs = {"text": text_address, "cell": cell_block}
        rig.names[text_address] = "text"
        rig.names[cell_block] = "cell"
        if self.box_type is None:
            return ptrs
        box = machine.alloc(0xA0)
        machine.w32(box, self.box_type)
        machine.w32(box + COUNT_FIELD, self.count_field)
        machine.w32(box + COLUMN_COUNT_FIELD, self.column_count & 0xFFFFFFFF)
        arena_size = NODE_GAP + self.node_count * NODE_STRIDE
        arena = machine.alloc(arena_size) if self.node_count else None
        for index in range(self.node_count):
            node = arena + NODE_GAP + index * NODE_STRIDE
            self.nodes.append(node)
            for slot in range(CELL_SLOTS):
                value = USED_CELL if (index, slot) in self.occupied else 0
                machine.w32(node + 4 * slot, value)
            if index + 1 < self.node_count:
                machine.w32(node + NEXT_OFFSET, node + NODE_STRIDE)
        machine.w32(box + FIRST_LINE_FIELD, self.nodes[0] if self.nodes else 0)
        ptrs["box"] = box
        ptrs["nodes"] = list(self.nodes)
        rig.names[box] = "box"
        scanned = [box + offset for offset in range(0, 0xA0, 4)]
        if arena is not None:
            scanned += [arena + offset for offset in range(0, arena_size, 4)]
        self.scan = scanned
        self.planted = {address: machine.r32(address) for address in scanned}
        return ptrs


def triad_events(line):
    return [("assert", line), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]


def plan(case, rig, mutation=None):
    """The events and the expected memory a real run must produce.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    ptrs = rig.ptrs
    buffer = base() - 16 - 0x800
    text_label = ptrs["text"]
    events = []
    stored = False
    store_at = None

    if case.box_type is None:
        line_number = WRONG_TYPE_LINE if mutation == "null_box_line" else NULL_BOX_LINE
        return triad_events(line_number), {}, stored, store_at
    if case.box_type != 4:
        line_number = COLUMN_LINE if mutation == "wrong_type_line" else WRONG_TYPE_LINE
        return triad_events(line_number), {}, stored, store_at

    # the bound a column must stay below, signed; one claim makes it inclusive and
    # another rejects every negative column
    if mutation == "negative_column_fatal":
        passes_bound = case.column >= 0
    elif mutation == "column_bound_off_by_one":
        passes_bound = case.column_count >= case.column
    else:
        passes_bound = case.column_count > case.column
    if not passes_bound:
        return triad_events(COLUMN_LINE), {}, stored, store_at

    count_value = BUFFER_UNITS - 1 if mutation == "ctor_count_wrong" else BUFFER_UNITS
    events.append(("ctor", buffer, 2, count_value))
    if mutation == "copy_direction_swapped":
        events.append(("copy", text_label, buffer))       # the claim reverses first copy
    else:
        events.append(("copy", buffer, text_label))

    # the walk: `line` hops from box+0x48 through +0x1c; a null answers early
    node = case.nodes[0] if case.nodes else 0
    short_walk = False
    under_count = mutation == "walk_uses_count" and case.line > 0 and case.line >= case.count_field
    if under_count:
        short_walk = True
    elif case.line > 0:
        for _ in range(case.line):
            if node == 0:
                short_walk = True
                break
            node = machine_next(case, node)
    if short_walk and mutation == "short_walk_wraps" and case.nodes:
        node = case.nodes[0]
        short_walk = False

    expected = {address: value for address, value in case.planted.items()}
    if short_walk or node == 0:
        return events, expected, stored, store_at

    slot_shift = 1 if mutation == "store_slot_offset_wrong" else 0
    cell_address = node + 4 * (case.column + slot_shift)
    current = case.planted.get(cell_address, 0)
    if current != 0 and mutation != "cell_overwrite_allowed":
        return events + triad_events(CELL_USED_LINE), expected, stored, store_at

    size = len(case.text) * 2 + 2 - (2 if mutation == "alloc_size_off_by_nul" else 0)
    alloc_line = ALLOC_LINE - 1 if mutation == "alloc_line_wrong" else ALLOC_LINE
    events.append(("alloc", size, label_for(ALLOC_FILE, rig.names), alloc_line, 0))
    events.append(("copy", ptrs["cell"], buffer))
    stored = True
    store_at = cell_address
    return events, expected, stored, store_at


def machine_next(case, node):
    """The link the real chain holds after this node (the arena knows)."""
    index = case.nodes.index(node)
    return case.nodes[index + 1] if index + 1 < len(case.nodes) else 0


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, (str, bool))
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.names = {}
    rig.case = case
    ptrs = case.arm(machine, rig)
    rig.ptrs = ptrs
    want = plan(case, rig, claim)
    fatal_value = None
    try:
        machine.call(FUNC, case.line, case.column, ecx=ptrs.get("box", 0),
                     edx=ptrs["text"], regs={"esi": SENTINEL_SI, "edi": SENTINEL_DI},
                     limit=200000)
    except Fatal as err:
        fatal_value = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want[0]:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want[0])}")
    if fatal_value is not None:
        if fatal_value != -1:
            diffs.append(f"the exit carried {fatal_value:#x}, the model wants -1")
    else:
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
        eax = mu.reg_read(UC_X86_REG_EAX)
        if eax != 1:
            diffs.append(f"EAX left at {eax:#x}, the model wants 1")
        esp = mu.reg_read(UC_X86_REG_ESP)
        if esp != base():
            diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
        for name, register, sentinel in (("ESI", UC_X86_REG_ESI, SENTINEL_SI),
                                             ("EDI", UC_X86_REG_EDI, SENTINEL_DI)):
            expect = 0 if claim == f"{name.lower()}_clobbered" else sentinel
            got = mu.reg_read(register)
            if got != expect:
                diffs.append(f"{name} left at {got:#x}, the model wants {expect:#x}")
    # where a store lands and what it leaves behind, word by word
    for address in case.scan:
        planted = case.planted[address]
        expect = ptrs.get("cell", 0) if address == want[3] else planted
        got = machine.r32(address)
        if got != expect:
            diffs.append(f"the word at {address:#x} is {got:#x}, the model wants {expect:#x}")
    if want[2] and case.text and wcstr(machine, ptrs["cell"]) != case.text:
        diffs.append(f"the new cell holds {wcstr(machine, ptrs['cell'])!r}, not {case.text!r}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                                                        # the plain set: line 1, column 1
        Case(box_type=None),                                           # a null control: fatal 0x1f9
        Case(box_type=5),                                              # not kind 4: fatal 0x1fa
        Case(column_count=3, column=3),                                # the bound itself: fatal 0x1fb
        Case(line=0, column=-1),                                       # a negative column passes and stores under node 0
        Case(count_field=1, line=1, column=0),                         # the count field disagrees; the walk ignores it
        Case(node_count=1, line=2, column=0),                          # the walk runs off the chain: nothing stored
        Case(line=1, column=1, occupied={(1, 1)}),                     # an occupied cell: fatal 0x20f
        Case(line=-5, column=4, text=""),                              # line at most zero takes the first node; empty text
    ]


def random_cases(rng, count):
    """Controls, chains and arguments of their own."""
    texts = ["", "a", "ab", "xyz", "long text here", " w ü "]
    cases = []
    for _ in range(count):
        box_type = rng.choice([4, 4, 4, 4, 5, None])
        node_count = rng.randrange(0, 5)
        column_count = rng.randrange(0, 7)
        occupied = set()
        if node_count and rng.randrange(2):
            occupied.add((rng.randrange(node_count), rng.randrange(CELL_SLOTS)))
        cases.append(Case(
            box_type=box_type,
            count_field=rng.randrange(0, 6),
            column_count=column_count,
            node_count=node_count,
            line=rng.choice([-3, -1, 0, 1, 2, 3, 5, rng.randrange(-2, 7)]),
            column=rng.choice([-3, -1, 0, rng.randrange(-2, column_count + 2)]),
            text=rng.choice(texts),
            occupied=occupied))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    kinds = "null" if case.box_type is None else str(case.box_type)
    return (f"box {kinds}, nodes {case.node_count}, count field {case.count_field}, "
            f"column count {case.column_count}, line {case.line}, column {case.column}, "
            f"text {case.text!r}, occupied {sorted(case.occupied)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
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
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()