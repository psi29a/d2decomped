#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005bf3e9 (skill_item_tome_cast): the carried item a scroll or a tome casts with.

    cd tools/emu && .venv/bin/python skill_item_tome_cast.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005bf3e9

The reading (Ghidra `Disasm 0x5bf3a0 0x5bf600`, 2026-12-28) is: two stack
arguments (`[EBP+8]` the skill id, `[EBP+0xc]` a second word the body does not
read), ECX the inventory record, `RET 8`. Its one caller is the branch out of
`FUN_005bf3d0`, which stores the unit in EDX and reads the inventory's first
node into EAX before jumping here. The body pushes ECX on entry, so
`FUN_0063b2c0` runs on that inventory record:

```
005bf3ed  CALL 0x0063b2c0                ; FUN_0063b2c0(ECX) -> the first node
005bf3f2  MOV EDI,EAX                    ; EDI = the node
005bf3f4  TEST EDI,EDI
005bf3f6  JZ 0x005bf493                  ; an empty inventory answers 0
```

Per node `FUN_0063dfd0` gives the carried item, then the loop tests it with
`FUN_00629bb0(item, 0x12)` (a book) and, on a zero answer,
`FUN_00629bb0(item, 0x16)` (a staff or a rod). It reads the item's stat slot
with `FUN_00627f80(item, 0)` and looks the row up with `FUN_006374b0(slot)`. A
book compares `[row+0xc]` against the skill id, a staff or a rod compares
`[row+8]`. When the row matches and `FUN_00625480(item, 0x46, 0)` answers above
0 the item is the one that feeds the skill, and
`FUN_0063e020(node)` — the signed byte at the item data's +0x69 — picks the
branch:

```
005bf440  PUSH EDI                       ; the node
005bf441  CALL 0x0063e020                ; FUN_0063e020(node) -> the item's owner id
005bf446  SUB EAX,0x1
005bf449  JZ 0x005bf4d1                  ; id 1: a use from the hand
005bf44f  SUB EAX,0x1
005bf452  JNZ 0x005bf493                 ; any other id: the walk ends, 0
005bf454  TEST ESI,ESI                   ; the item, always non-null here
005bf456  JNZ 0x005bf49e                 ; id 2: a belt item
```

The hand branch takes the item's y then its x (`FUN_0045ae20`, `FUN_0045adf0`,
fastcall on ECX) and calls `FUN_0055e170` (the C->S 0x20 use item) with
`(ECX = the node, stack: the item's id, x, y, &the skill id)`. The belt branch
takes them the other way round and calls `FUN_00562390` (the C->S 0x26 use
belt) with one extra leading zero word. Both answers are dropped and the
function returns 1; an empty inventory and the walk's end return 0.

The oracle builds a real inventory over game.exe's own item records, so
`FUN_0063b2c0`, `FUN_0063dfd0`, `FUN_0063e020` and `FUN_0063dfa0` run for
real against the ItemTypes tables the oracle installs. It scripts the Items
record lookup, the stat-slot reader (`FUN_00627f80`), the type test
(`FUN_00629bb0`), the row lookup (`FUN_006374b0`), the charge read, the two
coordinate accessors and the two packet senders, and checks which calls
happen, in what order, with which arguments, and the returned value.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5BF3E9

DATA_TABLES = 0x744304
ITEM_TYPES_COUNT = 0xBFC    # [tables+0xbfc]: the item type count the bound test uses
ITEM_TYPES_STRIDE = 0xC00   # [tables+0xc00]: the dwords per ItemTypes index
ITEM_TYPES_BITS = 0xC04     # [tables+0xc04]: the bit table's base
ITEM_TYPE_MASKS = 0x6CE268  # the 32 dwords FUN_00629bb0 tests a type against
TYPE_LIMIT = 0x100          # the item type count the oracle installs
CLASS_LIMIT = 4             # the ItemTypes indices the oracle fills in

ITEM_LIST_MAGIC = 0x1020304
ITEM_LIST_FIRST = 0xC       # the inventory's first item
ITEM_NODE_SIZE = 0x60       # a carried item is a unit: type +0, class +4, id +0xc
ITEM_NODE_MASK = 4          # the type word FUN_0063dfd0 requires
ITEM_NODE_CLASS = 4
ITEM_NODE_ID = 0xC          # the item's own id, what [ESI+0xc] reads
ITEM_NODE_DATA = 0x14       # its item data
ITEM_DATA_SIZE = 0x80
ITEM_DATA_STAT = 0x3E       # its first stat slot
ITEM_DATA_INV = 0x5C        # the inventory it sits in
ITEM_DATA_NEXT = 0x64       # the next item in the inventory's list
ITEM_DATA_OWNER = 0x69      # the owner id FUN_0063e020 sign-extends
ITEM_RECORD_SIZE = 0x40
ITEM_RECORD_BASE = 0x120    # the word the second-chance path of FUN_00629bb0 reads

ITEM_TYPE = 0x629BB0
ITEM_RECORD_OF = 0x6335F0
ITEM_STAT_SLOT = 0x627F80
ITEM_ROW = 0x6374B0
GET_STAT = 0x625480
UNIT_Y = 0x45AE20
UNIT_X = 0x45ADF0
USE_ITEM = 0x55E170
USE_BELT = 0x562390

TYPE_BOOK = 0x12
TYPE_STAFF = 0x16
STAT_CHARGES = 0x46
ROW_BOOK_SKILL = 0xC
ROW_STAFF_SKILL = 0x8
ROW_SIZE = 0x20
ROW_SLOTS = 0x40            # the stat slots the oracle fills in

OWNER_HAND = 1              # FUN_0063e020's answer that sends the use item packet
OWNER_BELT = 2              # the one that sends the use belt packet


class CaseFailure(Exception):
    pass


def tables(machine, pairs):
    """The ItemTypes bit table and the type mask words `FUN_00629bb0` indexes.

    `pairs` is a list of (ItemTypes index, item type) the inventory carries, so
    the test at 0x629c0b answers whether an item of that index carries that
    type. The mask words are game.exe's own .data and are cleared per case.
    """
    bits = machine.alloc(4 * CLASS_LIMIT * ITEM_TYPES_STRIDE)
    for index, item_type in pairs:
        machine.w32(bits + 4 * (index * ITEM_TYPES_STRIDE + (item_type >> 5)), 1)
    machine.mu.mem_write(ITEM_TYPE_MASKS, b"\1\0\0\0" * 32)
    machine.w32(DATA_TABLES + ITEM_TYPES_COUNT, TYPE_LIMIT)
    machine.w32(DATA_TABLES + ITEM_TYPES_STRIDE, ITEM_TYPES_STRIDE)
    machine.w32(DATA_TABLES + ITEM_TYPES_BITS, bits)
    return bits


def rows_of(machine):
    """A row block for `FUN_006374b0`, which answers `[rows + 0x20 * slot]`."""
    block = machine.alloc(ROW_SIZE * ROW_SLOTS)
    machine.w32(0x96CC60, 0x59C)
    machine.w32(0x96CC64, block)
    return block


def fixture(machine, items):
    """A real inventory over `items`, each a dict of the fields the walk reads.

    Returns (inventory, nodes). The inventory carries the magic `FUN_0063b2c0`
    tests and its +0xc points at the first item. Each item is a unit of type 4
    whose +0x14 points at an item data block; the walk follows the chain through
    those blocks, `FUN_0063dfa0` answering the word at `data + 0x64` and
    `FUN_0063e020` the signed byte at `data + 0x69`.
    """
    inv = machine.alloc(ITEM_RECORD_SIZE)
    machine.w32(inv, ITEM_LIST_MAGIC)
    machine.w32(inv + ITEM_LIST_FIRST, 0)
    nodes = []
    for spec in items:
        node = machine.alloc(ITEM_NODE_SIZE)
        data = machine.alloc(ITEM_DATA_SIZE)
        machine.w32(node, ITEM_NODE_MASK)                          # FUN_0063dfd0
        machine.w32(node + ITEM_NODE_CLASS, spec["class"])
        machine.w32(node + ITEM_NODE_ID, spec["item_id"])          # the [ESI+0xc]
        machine.w32(node + ITEM_NODE_DATA, data)
        machine.w32(data + ITEM_DATA_INV, inv)
        machine.mu.mem_write(data + ITEM_DATA_STAT, struct.pack("<H", spec["slot"] & 0xFFFF))
        machine.mu.mem_write(data + ITEM_DATA_OWNER, struct.pack("<b", spec["owner"]))
        nodes.append((node, data))
    for index, (_node, data) in enumerate(nodes):
        following = nodes[index + 1][0] if index + 1 < len(nodes) else 0
        machine.w32(data + ITEM_DATA_NEXT, following)
    machine.w32(inv + ITEM_LIST_FIRST, nodes[0][0] if nodes else 0)
    return inv, nodes


class Rig:
    """Installs the hooks and records what the walk asks for."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.rows = {}
        self.charges = {}
        self.coords = {}
        self.inv = 0
        self.unit = 0
        self.context = 0
        self.nodes = []
        self.by_node = {}
        self.record = 0
        self.stat_answers = {}

    def build(self, items):
        self.calls.clear()
        self.by_node.clear()
        self.stat_answers.clear()
        tables(self.machine, [(spec["class"], spec["type"]) for spec in items])
        rows_of(self.machine)
        self.inv, self.nodes = fixture(self.machine, items)
        for spec, (node, _data) in zip(items, self.nodes, strict=True):
            self.by_node[node] = spec
            self.rows[spec["slot"]] = spec["fields"]
            self.charges[node] = spec["charges"]
            self.coords[node] = (spec["x"], spec["y"])
        return [node for node, _data in self.nodes]

    def run(self, skill, unit=0, context=0):
        """Enter at the body's first instruction.

        The body belongs to `FUN_005bf3d0`, whose frame holds the two stack
        arguments; EBP is that frame, so `[EBP+8]` is the skill id and
        `[EBP+0xc]` the second word, and the pushes at 0x5bf3ea..0x5bf3ec leave
        room for the caller's own locals below.
        """
        machine = self.machine
        self.unit, self.context = unit, context
        frame = emu.STACK + emu.STACK_SIZE - 0x1000
        machine.w32(frame, 0)                       # the saved EBP the body pops
        machine.w32(frame + 4, emu.RET_MAGIC)       # the return address, RET 8 pops to
        machine.w32(frame + 8, skill & 0xFFFFFFFF)  # [EBP+8] the skill id
        machine.w32(frame + 0xC, context & 0xFFFFFFFF)  # [EBP+0xc], unread by the body
        machine.w32(frame - 4, self.unit)           # [EBP-4] the caller's EDX, the unit
        machine.w32(frame - 8, self.context)        # [EBP-8] the caller's ECX
        machine.mu.reg_write(UC_X86_REG_ESP, frame - 0x10)
        machine.mu.reg_write(UC_X86_REG_EBP, frame)
        self.frame = frame
        for register in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI,
                         UC_X86_REG_EDX):
            machine.mu.reg_write(register, 0)
        machine.mu.reg_write(UC_X86_REG_EAX, self.inv)   # the inventory, pushed at 0x5bf3ec
        machine.mu.emu_start(FUNC, emu.RET_MAGIC, count=4000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the body stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x} "
                              f"before returning")
        if machine.mu.reg_read(UC_X86_REG_ESP) != self.frame + 0x10:
            raise CaseFailure(f"ESP after return is {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                              f"want {self.frame + 0x10:#x}")
        answer = machine.mu.reg_read(UC_X86_REG_EAX)
        machine.w32(self.frame, 0)
        machine.mu.reg_write(UC_X86_REG_ESP, self.frame - 0x10)
        return answer

    # -- the hooks ------------------------------------------------------
    def spec_of(self, node):
        """The case's item spec for a carried item."""
        return self.by_node.get(node)

    def on_record(self, e):
        """FUN_006335f0: the Items record; its +0x120 word stays 0 so the
        second-chance path of FUN_00629bb0 answers 0."""
        return self.record

    def on_slot(self, e):
        """FUN_00627f80: the item's stat word at +0x3e + 2 * index."""
        spec = self.spec_of(e.arg(0))
        index = e.arg(1)
        slot = spec["slot"] if spec else 0
        self.calls.append(("slot", e.arg(0), index, slot))
        return slot

    def on_type(self, e):
        """FUN_00629bb0: the item's type against the ItemTypes bit for it."""
        spec = self.spec_of(e.arg(0))
        item_type = e.arg(1)
        index = spec["class"] if spec else 0
        self.calls.append(("type", e.arg(0), item_type, index))
        return 1 if spec and spec["type"] == item_type else 0

    def on_row(self, e):
        """FUN_006374b0: the stat row a slot selects."""
        slot = e.arg(0) & 0xFFFF
        self.calls.append(("row", slot))
        fields = self.rows.get(slot)
        if not fields:
            return 0
        block = self.machine.alloc(ROW_SIZE)
        for offset, value in fields.items():
            self.machine.w32(block + offset, value)
        return block

    def on_stat(self, e):
        """FUN_00625480: the item's charge count for the stat asked.

        The two charge mutants bend this read instead of the branch after it: one
        answers 0 for a book that carries charges, the other answers 0 for a book
        whose count is zero. Either way the walk skips a book it would take.
        """
        spec = self.spec_of(e.arg(0))
        charges = self.charges.get(e.arg(0), 0) if spec else 0
        charges = self.stat_answers.get(e.arg(0), charges)
        self.calls.append(("stat", e.arg(0), e.arg(1), e.arg(2), charges))
        return charges

    def on_unit_y(self, e):
        node = e.mu.reg_read(UC_X86_REG_ECX)
        spec = self.spec_of(node)
        self.calls.append(("y", node))
        return spec["y"] if spec else 0

    def on_unit_x(self, e):
        node = e.mu.reg_read(UC_X86_REG_ECX)
        spec = self.spec_of(node)
        self.calls.append(("x", node))
        return spec["x"] if spec else 0

    def on_use_item(self, e):
        self.calls.append(self.use_call("use_item", e))
        return 0

    def on_use_belt(self, e):
        self.calls.append(self.use_call("use_belt", e))
        return 0

    def use_call(self, name, e):
        """(name, the item's id, x, y, the skill id) out of a sender's frame.

        The four stack words are the item's id, then x, then y, then a pointer to
        the skill id, which is the last thing the body pushed before the call.
        """
        machine = self.machine
        return (name, e.arg(0), e.arg(1), e.arg(2), machine.r32(e.arg(3)))

    def install(self):
        machine = self.machine
        self.record = machine.alloc(ITEM_RECORD_SIZE)
        machine.hook(ITEM_RECORD_OF, self.on_record, 1)
        machine.hook(ITEM_STAT_SLOT, self.on_slot, 2)
        machine.hook(ITEM_TYPE, self.on_type, 2)
        machine.hook(ITEM_ROW, self.on_row, 1)
        machine.hook(GET_STAT, self.on_stat, 3)
        machine.hook(UNIT_Y, self.on_unit_y, 0)
        machine.hook(UNIT_X, self.on_unit_x, 0)
        machine.hook(USE_ITEM, self.on_use_item, 4)
        machine.hook(USE_BELT, self.on_use_belt, 5)


def model(items, skill, nodes, claim=None):
    """(calls, returned) the real run should produce.

    Both walk mutants drop the first item of the list, so one case that carries
    two items catches the two of them: the calls for the item that went missing
    are absent from what the walk asks for.
    """
    shown = items
    if claim == "empty_list_walks":
        shown = shown[1:]
        nodes = nodes[1:]
    elif claim == "next_item_dropped" and len(shown) > 1:
        shown = shown[:1]
    calls = []
    for index, item in enumerate(shown):
        node = nodes[index]
        book = item["type"] == TYPE_BOOK
        staff = item["type"] == TYPE_STAFF
        calls.append(("type", node, TYPE_BOOK, item["class"]))
        if not book:
            calls.append(("type", node, TYPE_STAFF, item["class"]))
        if not (book or staff):
            continue
        calls.append(("slot", node, 0, item["slot"]))
        calls.append(("row", item["slot"]))
        fields = item["fields"]
        if claim == "row_field_swapped":
            fields = dict(fields)
            fields[ROW_BOOK_SKILL], fields[ROW_STAFF_SKILL] = \
                fields[ROW_STAFF_SKILL], fields[ROW_BOOK_SKILL]
        if claim != "row_match_ignores_skill" \
                and fields[ROW_BOOK_SKILL if book else ROW_STAFF_SKILL] != skill:
            continue
        # 0x5bf481 jumps straight past the stat read: a staff or a rod carries no
        # charge count, so only a book is asked for one.
        if book:
            calls.append(("stat", node, STAT_CHARGES, 0, item["charges"]))
            # The two charge mutants bend the read at 0x5bf433 instead of the
            # branch: one answers 0 for a book that carries charges, the other
            # answers 0 for a book whose count is zero.
            if claim == "charges_test_signed":
                if item["charges"] == 0:
                    continue
            elif claim != "charges_test_dropped" and item["charges"] <= 0:
                continue
        owner = item["owner"]
        if claim == "owner_test_dropped":
            owner = OWNER_HAND
        elif claim == "owner_test_inverted":
            owner = OWNER_BELT if owner == OWNER_HAND else OWNER_HAND
        if owner == OWNER_HAND:
            calls += [("y", node), ("x", node)]
            x, y = item["x"], item["y"]
            if claim == "hand_takes_belt_order":
                x, y = y, x
            calls.append(("use_item", item["item_id"], x, y, skill))
            return (calls, 0 if claim == "answer_zero" else 1)
        if owner != OWNER_BELT:
            return (calls, 0)                       # any other id ends the walk
        calls += [("y", node), ("x", node)]
        x, y = item["x"], item["y"]
        if claim == "belt_takes_hand_order":
            x, y = y, x
        calls.append(("use_belt", item["item_id"], x, y, skill))
        return (calls, 0 if claim == "answer_zero" else 1)
    return (calls, 0)


CLAIMS = (
    "empty_list_walks",
    "next_item_dropped",
    "row_field_swapped",
    "row_match_ignores_skill",
    "charges_test_dropped",
    "charges_test_signed",
    "owner_test_dropped",
    "owner_test_inverted",
    "hand_takes_belt_order",
    "belt_takes_hand_order",
    "answer_zero",
)


def _item(index, owner, item_type, slot, row, charges, x, y):
    """`row` fills the field the item's type reads; the other field gets a miss.

    `index` is the item's place in the list and picks its ItemTypes index, which
    has to stay inside the indices the oracle fills in.
    """
    fields = {ROW_BOOK_SKILL: row, ROW_STAFF_SKILL: row}
    if item_type == TYPE_BOOK:
        fields[ROW_STAFF_SKILL] = -7
    elif item_type == TYPE_STAFF:
        fields[ROW_BOOK_SKILL] = -7
    return dict(item_id=0x100 + index, owner=owner, type=item_type, slot=slot,
                fields=fields, charges=charges, x=x, y=y, **{"class": index})


def _fixed():
    """Fixed cases, each one aimed at a branch of the walk."""
    out = []

    def add(_label, items, skill):
        out.append((items, skill))

    add("a book behind a book whose count is negative",
        [_item(0, 1, TYPE_BOOK, 7, 4, -4, 11, 22),
         _item(1, 1, TYPE_BOOK, 8, 3, 0, 51, 61)], 3)
    add("empty inventory", [], 3)
    add("a staff behind a book that misses its skill",
        [_item(0, 1, TYPE_BOOK, 7, 4, -4, 11, 22),
         _item(1, 1, TYPE_STAFF, 8, 3, 6, 51, 61)], 3)
    add("no type match", [_item(0, 1, TYPE_BOOK, 7, 4, -5, 11, 22)], 3)
    add("book with no charges", [_item(0, 1, TYPE_BOOK, 7, 3, -6, 11, 22)], 3)
    add("book with a negative count", [_item(0, 1, TYPE_BOOK, 7, 3, -4, 11, 22)], 3)
    add("book on the ground", [_item(0, -1, TYPE_BOOK, 7, 3, 5, 11, 22)], 3)
    add("staff in hand", [_item(0, 1, TYPE_STAFF, 9, 4, 2, 31, 41)], 4)
    add("belt book behind a dead one",
        [_item(0, 1, TYPE_BOOK, 7, 5, 4, 11, 22),
         _item(1, 2, TYPE_BOOK, 8, 3, 6, 51, 61)], 3)
    add("two books, the second feeds",
        [_item(0, 1, TYPE_BOOK, 7, 5, 4, 11, 22),
         _item(1, 1, TYPE_BOOK, 8, 3, 6, 51, 61)], 3)
    add("a staff behind a book",
        [_item(0, 1, TYPE_BOOK, 7, 3, 0, 11, 22),
         _item(1, 1, TYPE_STAFF, 9, 3, 8, 71, 81)], 3)
    add("a staff in the belt", [_item(0, 2, TYPE_STAFF, 9, 4, 2, 31, 41)], 4)
    add("a row that matches any skill",
        [_item(0, 1, TYPE_BOOK, 7, -1, 5, 11, 22),
         _item(1, 1, TYPE_BOOK, 8, 3, 6, 51, 61)], 3)
    add("a staff whose other field also matches",
        [_item(0, 1, TYPE_STAFF, 9, 4, 2, 31, 41),
         _item(1, 1, TYPE_STAFF, 10, 3, 8, 71, 81)], 4)
    return out


FIXED = _fixed()


def _self_check():
    """Each claim must diverge from the baseline model on a fixed case."""
    caught = set()
    for items, skill in FIXED:
        nodes = list(range(len(items)))
        baseline = model(items, skill, nodes)
        for claim in CLAIMS:
            try:
                bent = model(items, skill, nodes, claim=claim)
            except CaseFailure:
                bent = None
            if bent != baseline:
                caught.add(claim)
    return caught


_missing = [c for c in CLAIMS if c not in _self_check()]
if _missing:
    raise AssertionError(f"the fixed cases do not catch {_missing}")


def random_case(rng):
    """A random list of one to four items with random types, owners and charges."""
    count = rng.randrange(0, 4)
    # distinct slots: one slot carries one row, so two items must not share one
    slots = rng.sample(range(ROW_SLOTS), count)
    items = []
    for index, slot in enumerate(slots):
        items.append(_item(
            index,
            rng.choice((-1, 0, 1, 1, 2, 2, rng.randrange(-2, 4))),
            rng.choice((TYPE_BOOK, TYPE_STAFF, TYPE_BOOK, 0x14, 0x1A)),
            slot,
            rng.choice((rng.randrange(0, 6), rng.randrange(-2, 6))),
            rng.choice((0, 0, 1, rng.randrange(-3, 12))),
            rng.randrange(0, 40),
            rng.randrange(0, 40),
        ))
    return items, rng.randrange(0, 6)


def verify(machine, rig, case, claim=None):
    items, skill = case
    nodes = rig.build(items)
    if claim == "charges_test_dropped":
        # The read itself is the mutant's: a book that carries charges answers 0.
        rig.stat_answers = {node: 0 for node, item in zip(nodes, items, strict=True)
                            if item["type"] == TYPE_BOOK and item["charges"] > 0}
    elif claim == "charges_test_signed":
        # The count's own test reads zero: a book holding none feeds nothing.
        rig.stat_answers = {node: 0 for node, item in zip(nodes, items, strict=True)
                            if item["type"] == TYPE_BOOK and item["charges"] == 0}
    got = rig.run(skill)
    want_calls, want_ret = model(items, skill, nodes, claim=claim)
    if list(rig.calls) != want_calls:
        raise CaseFailure(f"calls {rig.calls} want {want_calls}")
    if got != (want_ret & 0xFFFFFFFF):
        raise CaseFailure(f"eax=0x{got:x} want 0x{want_ret & 0xFFFFFFFF:x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    total = max(args.count, len(FIXED))     # the hand cases always run, even at --count 1
    cases = list(FIXED)
    rng = random.Random(args.seed)
    while len(cases) < total:
        cases.append(random_case(rng))

    made = 0
    for case in cases[:total]:
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({case[1]}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005bf3e9 skill_item_tome_cast")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for case in cases[:total]:
                try:
                    verify(machine, rig, case, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005bf3e9.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()