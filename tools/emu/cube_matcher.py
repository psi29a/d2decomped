# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the Cube's stock 1.14d input matcher without opening a save.

    uv run python cube_matcher.py --exe /path/to/Game.exe --check
    uv run python cube_matcher.py --exe /path/to/Game.exe

The seven-slot walk and its shared used-item list (FUN_005658c0) and each
slot's matcher (FUN_00565010) run for real. Hooks supply the inventory
iteration, Items.txt rows and membership in the fixture's single item type.
The stock matcher reads stackability from the rows. The synthetic quantity
stat is available to the reader to distinguish a stack's units from item
records. A mod output also exposes the selected first-slot item's identity
and item level without running transmute or consuming anything.
"""
import argparse
import hashlib
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

from emu import RET_MAGIC, Emu

# gaps-runs: FUN_005658c0 FUN_00565010
MATCH = 0x5658C0
STOCK_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "cube_matcher_cases.inc"
ITEM_CODES = (b"aaa ", b"bbb ", b"ccc ")
TYPE_ID = 4
# (code index, quantity) for a normal item, a stackable base and another
# normal item. The first two share one type.
PLAIN = (0, 1)
STACK = (1, 1)
FULL = (1, 16)
OTHER = (2, 1)

# Each row has up to two inputs (selector, quantity) and three inventory
# items. Selector 0/1/2 is a class ID, 4 is a type and -1 is an unused slot.
CASES = (
    ("default_absent", ((0, 0),), ()),
    ("default_one", ((0, 0),), (PLAIN,)),
    ("default_extra", ((0, 0),), (PLAIN, PLAIN)),
    ("exact_below", ((0, 2),), (PLAIN,)),
    ("exact_equal", ((0, 2),), (PLAIN, PLAIN)),
    ("exact_above", ((0, 2),), (PLAIN, PLAIN, PLAIN)),
    ("exact_ignores_other", ((0, 2),), (PLAIN, OTHER, PLAIN)),
    ("stack_one_unit", ((1, 1),), (STACK,)),
    ("stack_many_units", ((1, 1),), (FULL,)),
    ("one_stack_cannot_fill_two", ((1, 2),), (FULL,)),
    ("stack_equal", ((1, 2),), (FULL, STACK)),
    ("stack_above", ((1, 2),), (FULL, STACK, FULL)),
    ("plain_type_extra", ((TYPE_ID, 1),), (PLAIN, PLAIN)),
    ("mixed_type_extra_plain_first", ((TYPE_ID, 1),), (PLAIN, FULL)),
    ("mixed_type_extra_stack_first", ((TYPE_ID, 1),), (FULL, PLAIN)),
    ("nonmatching_stack", ((0, 1),), (PLAIN, PLAIN, FULL)),
    ("same_slot_class_one_plain", ((0, 1), (0, 1)), (PLAIN,)),
    ("same_slot_class_one_stack", ((1, 1), (1, 1)), (FULL,)),
    ("first_slot_claims_both_stacks", ((1, 1), (1, 1)), (STACK, FULL)),
    ("separate_classes", ((0, 1), (2, 1)), (PLAIN, OTHER)),
    ("class_then_type_can_use_other", ((0, 1), (TYPE_ID, 1)), (PLAIN, FULL)),
    ("class_then_type_ignores_claimed", ((1, 1), (TYPE_ID, 1)), (PLAIN, FULL, PLAIN)),
    ("type_then_class_cannot_reuse", ((TYPE_ID, 1), (0, 1)), (PLAIN, FULL)),
    ("stack_then_plain", ((1, 1), (0, 1)), (STACK, PLAIN, FULL)),
    ("empty_slot_is_skipped", ((-1, 0), (0, 1)), (PLAIN,)),
)


class Oracle:
    def __init__(self, exe):
        if hashlib.sha256(exe.read_bytes()).hexdigest() != STOCK_SHA256:
            raise RuntimeError("expected the stock 1.14d Game.exe")
        self.machine = machine = Emu(str(exe))
        self.game = machine.alloc(0x100)
        self.row = machine.alloc(0x148)
        self.inventory = machine.alloc(0x40)
        self.outputs = machine.alloc(3 * 12)
        self.bases = [machine.alloc(0x180) for _ in ITEM_CODES]
        self.items = [machine.alloc(0x100) for _ in range(3)]
        self.item_data = [machine.alloc(0x80) for _ in self.items]
        self.quantities = {}
        self.next_item = {}
        self.first = 0

        for index, code in enumerate(ITEM_CODES):
            base = self.bases[index]
            machine.mu.mem_write(base + 0x80, code)
            machine.mu.mem_write(base + 0x132, bytes([index == 1]))
        for index, (unit, item_data) in enumerate(zip(self.items, self.item_data, strict=True)):
            machine.w32(unit, 4)
            machine.w32(unit + 0x14, item_data)
            machine.w32(item_data + 0x2C, 10 + index)
            machine.mu.mem_write(item_data + 0x45, b"\x03")

        machine.hook(0x63B2C0, self.first_item, 1)
        machine.hook(0x63DFA0, lambda stock: self.next_item[stock.arg(0)], 1)
        machine.hook(0x63DFD0, lambda stock: stock.arg(0), 1)
        machine.hook(0x6335F0, lambda stock: self.bases[stock.arg(0)], 1)
        machine.hook(0x629BB0, self.item_type, 2)
        machine.hook(0x625480, self.item_stat, 3)

    def first_item(self, stock):
        if stock.arg(0) != self.inventory:
            raise RuntimeError("the stock matcher read a different inventory")
        return self.first

    def item_type(self, stock):
        unit, requested = stock.arg(0), stock.arg(1)
        if requested != TYPE_ID:
            raise RuntimeError("the stock matcher read a different type")
        return int(stock.r32(unit + 4) in (0, 1))

    def item_stat(self, stock):
        if (stock.arg(1), stock.arg(2)) != (70, 0):
            raise RuntimeError("the stock matcher read an unexpected stat")
        return self.quantities[stock.arg(0)]

    def run(self, slots, items):
        machine = self.machine
        row = bytearray(0x148)
        row[0x4C] = 1  # output A's mod flag, shared by all three output slots
        for index, (selector, quantity) in enumerate(slots):
            if selector != -1:
                flags = 2 if selector == TYPE_ID else 1
                struct.pack_into("<HHHBB", row, 0x14 + index * 8, flags, selector, 0, 0, quantity)
        machine.mu.mem_write(self.row, bytes(row))
        machine.mu.mem_write(self.outputs, bytes(3 * 12))
        units = self.items[:len(items)]
        self.first = units[0] if units else 0
        self.next_item = dict(zip(units, units[1:] + [0], strict=False))
        self.quantities = {}
        for unit, (base, quantity) in zip(units, items, strict=True):
            machine.w32(unit + 4, base)
            self.quantities[unit] = quantity

        accepted = machine.call(MATCH, self.game, self.outputs, regs={"ebx": self.row, "edi": self.inventory}, limit=100000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != RET_MAGIC or accepted not in (0, 1):
            raise RuntimeError("stock Cube matcher did not return a Boolean result")
        if not accepted:
            return False, -1
        results = list(struct.iter_unpack("<III", machine.read(self.outputs, 3 * 12)))
        if any(result != results[0] for result in results):
            raise RuntimeError("stock outputs selected different sources")
        unit, base, level = results[0]
        if unit == 0 and base == 0 and level == 0:
            return True, -1
        if unit not in units or base != 0 or level != 10 + units.index(unit):
            raise RuntimeError("stock output source or item level did not match the inventory")
        return True, units.index(unit)


def fixture_pairs(values, length):
    values = values + ((-1, 0),) * (length - len(values))
    return "{ " + ", ".join(f"{{ {key}, {count} }}" for key, count in values) + " }"


def generate(oracle):
    lines = [
        "// Stock 1.14d, FUN_005658c0 and FUN_00565010, from tools/emu/cube_matcher.py.",
        "// name, two {selector, required}, three {item class, stack quantity}, accepts, output source index",
    ]
    for name, slots, items in CASES:
        matched, source = oracle.run(slots, items)
        lines.append(f'    {{ "{name}", {fixture_pairs(slots, 2)}, {fixture_pairs(items, 3)}, '
                     f'{str(matched).lower()}, {source} }},')
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="compare stock output to the checked-in fixture")
    args = parser.parse_args()
    output = generate(Oracle(args.exe))
    if not args.check:
        print(output, end="")
    elif output != FIXTURE.read_text(encoding="utf-8"):
        parser.exit(1, f"Stock results differ from {FIXTURE}\n")
    else:
        print(f"Stock results match {FIXTURE.name} ({len(CASES)} cases)")


if __name__ == "__main__":
    main()
