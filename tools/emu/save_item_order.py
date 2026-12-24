# SPDX-License-Identifier: GPL-3.0-or-later
"""The order one inventory's items are saved in (FUN_005317b0) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python save_item_order.py [cases [seed]]
    .venv/bin/python save_item_order.py inc --out ../../tests/save_item_order_cases.inc

# gaps-runs: 005317b0 00531750 005316d0

Runs the real FUN_005317b0 with its count (FUN_00531750) and its item step
(FUN_005316d0) over a scripted inventory list: the walk (FUN_0063b2c0,
FUN_0063dfa0, FUN_0063dfd0, FUN_0063e020), the hands (FUN_0063bef0,
FUN_0063bde0), the cursor (FUN_0063c1e0) and a worn
item's slot (FUN_00627d40) are hooked. The bit
writer (FUN_006313e0) is hooked too: it writes the item's number and
answers 1 byte, so the output is the order. test_save_item_order asks
rules::save_order for the same.
"""
import argparse
import random
import struct

import emu

SAVE = 0x5317B0
SERIALIZE = 0x6313E0
HAND, SLOT = 0x63BDE0, 0x627D40
WORN, STORED = 3, 1


class Game:
    def __init__(self):
        self.machine = machine = emu.Emu()
        self.items, self.wielded, self.cursor = [], 0, 0
        machine.hook(0x63B2C0, lambda e: 1 if self.items else 0, 1)
        machine.hook(0x63DFA0, lambda e: e.arg(0) + 1 if e.arg(0) < len(self.items) else 0, 1)
        machine.hook(0x63DFD0, lambda e: self.units[e.arg(0) - 1], 1)
        machine.hook(0x63E020, lambda e: WORN if self.items[e.arg(0) - 1] else STORED, 1)
        machine.hook(0x63C1E0, lambda e: self.cursor, 1)
        machine.hook(0x63BEF0, lambda e: self.wielded, 1)
        machine.hook(HAND, lambda e: self.hand(e.arg(1)), 2)
        machine.hook(SLOT, lambda e: self.items[self.units.index(e.arg(0))] if e.arg(0) in self.units else 0, 1)
        machine.hook(SERIALIZE, self.serialize, 6)
        self.units = []
        for number in range(1, 13):
            unit = machine.alloc(0x100)
            machine.w32(unit, 4)
            machine.w32(unit + 0xC, number)
            self.units.append(unit)

    def hand(self, slot):
        return self.units[self.items.index(slot)] if slot in self.items else 0

    def serialize(self, machine):
        machine.mu.mem_write(machine.arg(1), struct.pack("B", machine.r32(machine.arg(0) + 0xC)))
        return 1

    def order(self, slots, wielded, cursor):
        """The items' numbers (1 up) as written; `slots`: each one's body slot, 0 in the bags."""
        machine = self.machine
        self.items, self.wielded = slots, self.hand_of(slots, wielded)
        self.cursor = self.units[11] if cursor else 0
        buffer = machine.alloc(0x2000)
        machine.call(SAVE, 1, buffer, 0x2000, 1, 0, 0, limit=2_000_000)
        head = machine.read(buffer, 4)
        count = struct.unpack("<H", head[2:])[0]
        assert head[:2] == b"JM" and count == len(slots) + bool(cursor), (head, slots)
        return list(machine.read(buffer + 4, count))

    def hand_of(self, slots, wielded):
        return self.units[slots.index(wielded)] if wielded else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("cases", nargs="?", type=int, default=40)
    parser.add_argument("seed", nargs="?", type=int, default=1223)
    parser.add_argument("--out")
    options = parser.parse_args()
    game, rng = Game(), random.Random(options.seed)
    text = "// Stock game.exe 1.14d, FUN_005317b0; tools/emu/save_item_order.py inc.\n"
    text += "// each item's body slot (0 stored) in list order, the wielded weapon's slot (0 none), the order written\n"
    for _ in range(options.cases):
        slots = [slot for slot in (1, 3, 4, 5, 6) if rng.random() < 0.7] + [0] * rng.randint(0, 4)
        rng.shuffle(slots)
        wielded = rng.choice([0] + [slot for slot in (4, 5) if slot in slots])
        with_cursor = game.order(slots, wielded, True)
        order = game.order(slots, wielded, False)
        assert with_cursor == order + [12], (slots, with_cursor)
        text += "    {{ {{ {} }}, {}, {{ {} }} }},\n".format(", ".join(map(str, slots)), wielded, ", ".join(map(str, order)))
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as out:
            out.write(text)
        print(f"{options.cases} cases -> {options.out}")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
