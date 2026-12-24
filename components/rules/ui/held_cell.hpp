// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <algorithm>

namespace d2d::rules {

// The grid cell the item in hand goes to, one axis (FUN_00486bd0; tools/emu/held_cell.py): `offset` the mouse from the grid's
// start, `box` a cell, `size` the item's cells, `art` its picture's own pixels. An item as long as the grid goes to its start.
[[nodiscard]] constexpr int held_cell(int offset, int box, int size, int cells, int art) {
    int cell = (size % 2 == 0 ? offset + art / 4 : offset) / box;
    if (size == cells) cell = cells / 2;
    return size > 1 ? std::max(cell - size / 2, 0) : cell;
}

}  // namespace d2d::rules
