// SPDX-License-Identifier: GPL-3.0-or-later
// The mouse on a vendor's store (docs/research/re/store.md): its tabs, its buttons and the right button.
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

// Where a right press lands with a store open: on a stock item, elsewhere on the vendor's half, on the
// inventory's grid, or elsewhere (the belt takes its own).
enum class StoreSpot { kStock, kVendor, kBag, kElsewhere };
struct StoreRightPress { int mode = 0; bool buys = false; };
// Store::mode (0 none, 1 Buy, 2 Sell, 3 Repair) after a right press and whether it buys what's under it
// (FUN_00491ad0, FUN_004917c0). Oracle: tools/emu/store_right_click.py.
[[nodiscard]] constexpr StoreRightPress store_right_press(int mode, StoreSpot spot, bool in_hand) {
    if (spot == StoreSpot::kBag || in_hand || mode > 1) return { 0, false };
    if (spot == StoreSpot::kStock) return { mode, true };
    return { spot == StoreSpot::kVendor ? 0 : mode, false };
}

}  // namespace d2d::client
