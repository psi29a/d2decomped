// SPDX-License-Identifier: GPL-3.0-or-later
// The Controls panel's list at 800 x 600, where game.exe puts it: its corner, column, rows shown and the mouse's
// place in it (tests/test_controls_layout.cpp runs these against game.exe).
#pragma once

#include "common.hpp"

#include <algorithm>

namespace d2d::client::controls {

inline constexpr int kWidth = int(kScreenWidth), kHeight = int(kScreenHeight);
inline constexpr int kLeft = (kWidth - 0x26c) / 2, kTop = (kHeight - 0x1a4) / 2;   // the panel's corner (90, 90)
inline constexpr int kColumn = (kWidth - 2 * kLeft - 0x31) / 3;                      // 190
inline constexpr int kShown = 15;                                                    // rows on screen

// The list's last first row (FUN_004a44c0): rows - 15, 0 with 15 rows or fewer.
constexpr int last_first_row(int rows) { return rows > kShown ? rows - kShown : 0; }
// The mouse over the list's rows (FUN_004a47f0), edges in.
constexpr bool in_list(int mouse_x, int mouse_y) {
    return mouse_x >= kLeft + 0x12 && mouse_x <= kLeft + (kColumn + 6) * 3 && mouse_y >= kTop + 0x28 && mouse_y <= kTop + 0x136;
}
// The row under the mouse (FUN_004a4720): the first shown whose bottom is at or below it, else the one past the
// shown rows, at most the last.
constexpr int row_at(int scroll, int rows, int mouse_y) {
    for (int i = 0; i < kShown && scroll + i < rows; ++i)
        if (mouse_y <= kTop + 0x3a + 18 * i) return scroll + i;
    return std::min(scroll + kShown, rows - 1);
}
// The key column under the mouse (FUN_004a4780): 1 the first, 0 the second.
constexpr int column_at(int mouse_x) { return mouse_x < kLeft + 0x12 + 2 * kColumn ? 1 : 0; }

}  // namespace d2d::client::controls
