// SPDX-License-Identifier: GPL-3.0-or-later
// The menus' cursor (FUN_004f97e0): `ohand`'s first frame, still, its bottom-left a row above the mouse. The game's
// own cursor (input/cursor_anim.hpp) turns and presses.
#pragma once

namespace d2d::client {

struct MenuHand {
    bool drawn;
    int x, y;
    constexpr bool operator==(const MenuHand&) const = default;
};

// `shown`: the mouse has moved over the window (0x72dc3c). A mouse past the left or top edge counts as on it.
constexpr MenuHand menu_hand(bool shown, int mouse_x, int mouse_y) {
    if (!shown) return { false, 0, 0 };
    return { true, mouse_x > 0 ? mouse_x : 0, (mouse_y > 0 ? mouse_y : 0) - 1 };
}

}  // namespace d2d::client
