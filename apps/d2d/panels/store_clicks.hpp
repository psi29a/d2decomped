// SPDX-License-Identifier: GPL-3.0-or-later
// The mouse on a vendor's store (docs/research/re/store.md): its tabs and its buttons.
#pragma once

#include <algorithm>
#include <array>
#include <cstddef>

namespace d2d::client {

// The tab open after a left press at (x, y) past the panel's corner (FUN_00491d20): the one under it when it
// has stock, else the one open. Another one opens with cursor_switch. Oracle: tools/emu/store_tab_click.py.
[[nodiscard]] constexpr int store_tab_press(int open, const std::array<bool, 4>& stocked, int x, int y) {
    if (x < 0 || x > 319 || y < 1 || y > 31) return open;
    const int under = std::max(x - 1, 0) / 80;
    return stocked[std::size_t(under)] ? under : open;
}

// Does a press on button `index` make a sound (cursor_pass, 0x49214f)? All but a vendor's empty slot, who
// repairs nothing (FUN_00487ed0). Oracle: tools/emu/store_button_press.py.
[[nodiscard]] constexpr bool store_button_live(bool repairer, int index) { return repairer || index != 2; }

}  // namespace d2d::client
