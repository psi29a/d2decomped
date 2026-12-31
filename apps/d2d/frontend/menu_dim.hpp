// SPDX-License-Identifier: GPL-3.0-or-later
// What a menu's question or message box does to the screen behind it.
#pragma once

namespace d2d::client {

// The rectangle halved to black, right and bottom past its end: the software renderer stops a column and a row short
// of the screen's edge (tools/emu/menu_dim.py).
struct MenuDim {
    int left, top, right, bottom;
};
constexpr MenuDim menu_dim(int width, int height) { return { 0, 0, width - 1, height - 1 }; }

}  // namespace d2d::client
