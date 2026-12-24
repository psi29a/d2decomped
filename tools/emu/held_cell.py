# SPDX-License-Identifier: GPL-3.0-or-later
"""The grid cell an item in hand goes to in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python held_cell.py
    .venv/bin/python held_cell.py inc --out ../../tests/held_cell_cases.inc

# gaps-runs: 00486bd0 00487000

Runs the click's FUN_00486bd0 and the hover's FUN_00487000 on the same mouse,
grid and item: an axis at a time, box 29, every item size 1..4 on grids of 4, 6,
8 and 10 cells, the art 28 px a cell. Only the item's size (FUN_006286c0) and its
art's (FUN_004dbea0) are hooked. The .inc: offset into the grid, box, item size,
grid cells, art size, the cell; then whether the hover takes it (0: the item hangs
over the far edge, the hover keeps its last cell).
"""
import argparse

import emu

BOX, LEFT, TOP = 29, 400, 100
HOVER_X, HOVER_Y, OLD = 0x721E4C, 0x721E50, 77


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("print", "inc"), default="print")
    parser.add_argument("--out")
    options = parser.parse_args()
    machine = emu.Emu()
    unit, layout, out = machine.alloc(0x100), machine.alloc(0x40), machine.alloc(8)
    machine.w32(unit, 4)
    size, art = [1, 1], [28, 28]

    def item_size(e):
        e.mu.mem_write(e.arg(1), bytes([size[0]]))
        e.mu.mem_write(e.arg(2), bytes([size[1]]))
        return 0

    def art_size(e):
        e.w32(e.arg(1), art[0])
        e.w32(e.arg(2), art[1])
        return 0
    machine.hook(0x6286C0, item_size, 5)
    machine.hook(0x4DBEA0, art_size, 3)
    machine.hook(0x44DCC0, lambda e: 1, 0)
    machine.hook(0x621050, lambda e: 0, 3)
    text = "// Stock game.exe 1.14d; tools/emu/held_cell.py inc.\n// offset, box, item size, grid cells, art size, cell, taken by the hover\n"
    for cells in (4, 6, 8, 10):
        machine.mu.mem_write(layout, bytes([cells, cells]))
        machine.w32(layout + 4, LEFT)
        machine.w32(layout + 0xC, TOP)
        machine.mu.mem_write(layout + 0x14, bytes([BOX, BOX]))
        for item in range(1, 5):
            size[:] = [item, item]
            art[:] = [28 * item] * 2
            for offset in range(0, BOX * cells + 1, 1 if cells == 8 else 7):
                x, y = LEFT + offset, TOP + offset
                machine.call(0x486BD0, x, y, out, out + 4, ecx=unit, regs={"eax": layout})
                cell = machine.s32(out)
                assert cell == machine.s32(out + 4)
                machine.w32(HOVER_X, OLD)
                machine.w32(HOVER_Y, OLD)
                machine.call(0x487000, unit, 0, unit, x, y, 0, regs={"eax": layout})
                hover = machine.s32(HOVER_X)
                assert hover == machine.s32(HOVER_Y) and hover in (cell, OLD)
                assert (hover == OLD) == (item > 1 and cell + item > cells)
                text += f"    {{ {offset}, {BOX}, {item}, {cells}, {28 * item}, {cell}, {int(hover != OLD)} }},\n"
    if options.mode == "inc":
        with open(options.out, "w", encoding="utf-8") as file:
            file.write(text)
        print(f"{text.count('{')} cases -> {options.out}")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
