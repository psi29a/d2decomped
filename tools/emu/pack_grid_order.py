# SPDX-License-Identifier: GPL-3.0-or-later
"""The order game.exe's pack-grid walk (FUN_0063cd80) gives after items are placed, lifted and put back.

    export D2_MPQ_DIR=/path/to/d2
    uv run python pack_grid_order.py                     # game.exe against the reading
    uv run python pack_grid_order.py --mutation-check
    uv run python pack_grid_order.py inc 200 1 > ../../tests/pack_grid_order_cases.inc

The gem shrine (FUN_00582c40) takes the first gem of that walk. A case places
1x1 items on a 10x4 pack with FUN_0063afd0 (which removes, then appends to the
item list and the grid's list: FUN_0063aaf0, FUN_0063af20, FUN_0063af70),
lifts some with FUN_0063aaf0, puts them back, and walks the grid. Those run as
game.exe's own, with the cell test and fill (FUN_0063a8a0, FUN_0063a910).
Hooked: the item's size, the grid's size row, its coordinate setters, the id
and stat calls, and the walk's type test (every item passes). No MPQ data is
read. An answer line is the items' numbers in walk order;
tests/test_pack_grid_order.cpp checks rules::put_in_grid against them.
"""
# gaps-runs: 0x63afd0 0x63aaf0 0x63af20 0x63af70 0x63cd80
import random
import sys

import emu

COLS, ROWS = 10, 4
MAGIC = 0x1020304
MUTANTS = ("newest_first", "by_cell", "moved_keeps_place")


def cases(count, seed):
    """Random (items, ops): each op is (item, cell) to place or move, or (item, None) to lift."""
    rng = random.Random(seed)
    made = []
    for _ in range(count):
        items = rng.randint(2, 8)
        ops, at = [], {}
        for _ in range(rng.randint(items, 24)):
            item = rng.randrange(items)
            if item in at and rng.random() < 0.25:
                del at[item]
                ops.append((item, None))
                continue
            cell = rng.choice([c for c in range(COLS * ROWS) if c not in at.values()])
            at[item] = cell
            ops.append((item, cell))
        made.append((items, ops))
    return made


class Game:
    """game.exe with one player's empty inventory and the items of a case."""

    def __init__(self, exe=None):
        """Hook the callees outside the claim."""
        e = self.e = emu.Emu(exe=exe)
        e.hook(0x6286C0, self.size, 5)
        e.hook(0x65C1F0, lambda _: e.mu.mem_write(e.arg(2), bytes([COLS, ROWS])) or 0, 3)
        e.hook(0x621050, lambda _: 0, 3)
        e.hook(0x620470, lambda _: e.w32(e.r32(e.arg(0) + 0x2C) + 0xC, e.arg(1)) or 0, 2)
        e.hook(0x6204C0, lambda _: e.w32(e.r32(e.arg(0) + 0x2C) + 0x10, e.arg(1)) or 0, 2)
        for address in (0x629ED0, 0x6277F0, 0x628280):
            e.hook(address, lambda _: 0, 2)
        e.hook(0x629BB0, lambda _: 1, 2)
        self.base = e.brk

    def size(self, _):
        """FUN_006286c0: every item is 1x1."""
        self.e.mu.mem_write(self.e.arg(1), b"\x01")
        self.e.mu.mem_write(self.e.arg(2), b"\x01")
        return 0

    def walk(self, items, ops):
        """The item numbers FUN_0063cd80 gives after the ops."""
        e = self.e
        e.brk = self.base
        inv, grids, cells, owner = e.alloc(0x40), e.alloc(3 * 16), e.alloc(4 * COLS * ROWS), e.alloc(0x40)
        e.w32(inv, MAGIC)
        e.w32(inv + 8, owner)
        e.w32(inv + 0x14, grids)
        e.w32(inv + 0x18, 3)
        e.mu.mem_write(grids + 2 * 16 + 8, bytes([COLS, ROWS]))
        e.w32(grids + 2 * 16 + 0xC, cells)
        units = []
        for number in range(items):
            unit, data, path = e.alloc(0x60), e.alloc(0x80), e.alloc(0x20)
            e.w32(unit, 4)
            e.w32(unit + 0xC, 100 + number)
            e.w32(unit + 0x14, data)
            e.w32(unit + 0x2C, path)
            units.append(unit)
        for item, cell in ops:
            unit = units[item]
            if cell is None:
                e.call(0x63AAF0, ecx=unit, require_return=True, limit=20000)
                continue
            placed = e.call(0x63AFD0, cell % COLS, cell // COLS, 2, 0, regs={"eax": inv, "ebx": unit},
                            require_return=True, limit=20000)
            if not placed:
                raise SystemExit(f"pack_grid_order: item {item} refused at cell {cell}")
        order, after = [], 0
        while (after := e.call(0x63CD80, inv, 0, after, require_return=True, limit=20000)):
            order.append(units.index(after))
            if len(order) > items:
                raise SystemExit("pack_grid_order: the walk loops")
        return order


def model(ops, mutant=None):
    """The reading: a placed item leaves its old place in the list and joins the end; a lifted one leaves."""
    order, at = [], {}
    for item, cell in ops:
        if item in order and not (mutant == "moved_keeps_place" and cell is not None):
            order.remove(item)
        if cell is None:
            at.pop(item, None)
            continue
        at[item] = cell
        if item not in order:
            order.insert(0 if mutant == "newest_first" else len(order), item)
    return sorted(order, key=at.get) if mutant == "by_cell" else order


def line(seq, items, ops):
    """A case as text: `seq items n op...`, an op `item:cell`, the cell -1 to lift."""
    text = " ".join(f"{item}:{-1 if cell is None else cell}" for item, cell in ops)
    return f"{seq} {items} {len(ops)} {text}"


def main():
    """Compare game.exe with the reading, or print the frozen cases."""
    inc = len(sys.argv) > 1 and sys.argv[1] == "inc"
    count, seed = (int(sys.argv[2]), int(sys.argv[3])) if inc else (400, 7)
    game = Game()
    made = cases(count, seed)
    answers = [game.walk(items, ops) for items, ops in made]
    for seq, ((_, ops), answer) in enumerate(zip(made, answers)):
        if answer != model(ops):
            raise SystemExit(f"pack_grid_order: case {seq}: game.exe {answer}, read {model(ops)}")
    if inc:
        print(f"// game.exe's FUN_0063cd80 walk (tools/emu/pack_grid_order.py inc {count} {seed}): a case line, then its answer.")
        for seq, ((items, ops), answer) in enumerate(zip(made, answers)):
            print(f'{{ "{line(seq, items, ops)}",\n  "{" ".join(map(str, (seq, *answer)))}" }},')
        return
    print(f"pack_grid_order: {len(made)} cases match game.exe")
    if "--mutation-check" in sys.argv:
        for mutant in MUTANTS:
            caught = sum(answer != model(ops, mutant) for (_, ops), answer in zip(made, answers))
            if not caught:
                raise SystemExit(f"pack_grid_order: mutant {mutant} not caught")
            print(f"  mutant {mutant}: caught in {caught} cases")


if __name__ == "__main__":
    main()
