# SPDX-License-Identifier: GPL-3.0-or-later
"""Check FUN_00487230 (an inventory body-slot box's item) against d2d's rules::arm_box_item.

Run from tools/emu after setting D2_MPQ_DIR:
    uv run python arm_box.py --mutation-check

FUN_00487230 takes the box index on the stack (ret 4), the inventory in EAX and
the player in EBX (its inventory at +0x60). Hooked: the cursor item
(FUN_0063c1e0), how the hands wield (FUN_0063d340, the case's value), the item in
a body slot (FUN_0063bde0: fake item pointers by slot) and the type test
(FUN_00629bb0: 0x23 xbow, 0x1b bow, by the case's kinds). The panel mode
0x7bcbf0 is written (4: a store's repair button on); 0x7bcbf4 / 0x7bcbf8 start
at 0. The item it leaves in 0x7bcbf4 is compared with the model, wear.hpp's
arm_box_item with hands_wield's value given (tools/emu/weapon_wield.py checks
that one), and 0x7bcbe8 with "an item picked or a cursor item".
"""
import argparse
import itertools

import emu

HOVER = 0x487230
LIMIT = 2000
HOVERED, SHOWN, MODE = 0x7BCBF4, 0x7BCBE8, 0x7BCBF0
KINDS = (None, "plain", "bow", "xbow")
TYPE_OF = {0x1B: "bow", 0x23: "xbow"}


def arm_box(case, mutation=None):
    """wear.hpp's arm_box_item over the case's slots; the slot picked, or None."""
    if case["cursor"]:
        return None
    slot, items = case["slot"], case["items"]
    in_slot = slot if items.get(slot) else None
    right, left = items.get(4), items.get(5)
    if slot not in (4, 5) or not (right or left) or case["wield"] != 2:
        return in_slot
    first = 4 if right else 5
    shooter = lambda at: at is not None and items.get(at) in ("bow", "xbow")
    if mutation == "no_bow_test":
        shooter = lambda at: False
    if in_slot is not None:
        return in_slot if shooter(first) or shooter(in_slot) else first
    return first if case["repairing"] or mutation == "empty_always" else None


class Panel:
    """FUN_00487230 over a fake inventory, its leaves hooked."""

    def __init__(self):
        """Lay out the player and its inventory, a fake item per slot; hook the leaves."""
        self.machine = machine = emu.Emu()
        self.inventory = machine.alloc(0x40)
        self.player = machine.alloc(0x100)
        machine.w32(self.player + 0x60, self.inventory)
        self.items = {slot: machine.alloc(0x10) for slot in range(1, 11)}
        self.by_item = {item: slot for slot, item in self.items.items()}
        self.case = {}
        machine.hook(0x63C1E0, lambda current: self.items[1] if self.case["cursor"] else 0, 1)
        machine.hook(0x63D340, lambda current: self.case["wield"] & 0xFFFFFFFF, 2)
        machine.hook(0x63BDE0, self.slot_item, 2)
        machine.hook(0x629BB0, self.type_of, 2)

    def slot_item(self, current):
        """FUN_0063bde0(inventory, slot): the case's item there, or 0."""
        slot = current.arg(1)
        return self.items[slot] if self.case["items"].get(slot) else 0

    def type_of(self, current):
        """FUN_00629bb0(item, type): 1 when the item's kind is that type."""
        kind = self.case["items"].get(self.by_item.get(current.arg(0)))
        return int(kind is not None and TYPE_OF.get(current.arg(1)) == kind)

    def run(self, case):
        """The slot of the item left in 0x7bcbf4 (None: 0) and 0x7bcbe8."""
        self.case = case
        machine = self.machine
        machine.w32(MODE, 4 if case["repairing"] else 0)
        for address in (HOVERED, 0x7BCBF8, SHOWN):
            machine.w32(address, 0)
        machine.call(HOVER, case["slot"], regs={"eax": self.inventory, "ebx": self.player}, limit=LIMIT)
        hovered = machine.r32(HOVERED)
        return (self.by_item[hovered] if hovered else None), machine.r32(SHOWN)


def cases():
    """Every box, cursor, wield, hand kinds, a third slot's item and repair state."""
    for slot, cursor, wield, right, left, head, repairing in itertools.product((1, 4, 5), (False, True), (-1, 1, 2), KINDS, KINDS,
                                                                              (None, "plain"), (False, True)):
        items = {at: kind for at, kind in ((4, right), (5, left), (1, head)) if kind}
        yield {"slot": slot, "cursor": cursor, "wield": wield, "items": items, "repairing": repairing}


def check(panel, mutation=None):
    """The cases whose result differs from the model."""
    differ = []
    for case in cases():
        hovered, shown = panel.run(case)
        want = arm_box(case, mutation)
        if hovered != want or shown != int(want is not None or case["cursor"]):
            differ.append((case, hovered, shown, want))
    return differ


def main():
    """Run the cases, then (--mutation-check) require each mutant to be caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    panel = Panel()
    total = sum(1 for _ in cases())
    differ = check(panel)
    if differ:
        raise SystemExit(f"FAIL: {len(differ)} of {total} cases differ, first {differ[0]}")
    print(f"ok: {total} FUN_00487230 cases match arm_box_item")
    if args.mutation_check:
        for mutation in ("no_bow_test", "empty_always"):
            caught = check(panel, mutation)
            if not caught:
                raise SystemExit(f"mutation {mutation}: NOT caught")
            print(f"mutation {mutation}: caught ({len(caught)} differ)")


if __name__ == "__main__":
    main()
