// SPDX-License-Identifier: GPL-3.0-or-later
// D2Win's scroll bar (its mouse FUN_00508120, its release FUN_00508310, its cels FUN_00508370; tools/emu/scroll_bar.py).
#pragma once

#include <algorithm>

namespace d2d::rules {

struct ScrollBar {
    int left = 0, bottom = 0, width = 0, height = 0;
    int row = 0, last = 0;                     // the row it's at, 0 to `last`; with no `last` it isn't there
    bool up_held = false, down_held = false, thumb_held = false;

    [[nodiscard]] constexpr int run() const { return height - 30; }
    [[nodiscard]] constexpr int thumb() const { return row * run() / last; }          // down from its highest place

    // A press; and a held thumb, each frame. False: the mouse is outside the bar's columns. A thumb is held outside its rows too.
    constexpr bool press(int mouse_x, int mouse_y) {
        if (last <= 0 || run() <= 0 || mouse_x < left || mouse_x > left + width) return false;
        const int down = mouse_y - (bottom - height);
        if (down >= thumb() + 10 && down <= thumb() + 20) thumb_held = true;
        if (down < 11 && !down_held && !thumb_held) {
            up_held = true;
            --row;
        } else if (down > height - 10 && !up_held && !thumb_held) {
            down_held = true;
            ++row;
        } else if (!up_held && !down_held) {
            const int page = std::max(last / std::max(run() / 10, 1), 1);
            if (thumb_held) row = (down - 11) * last / run();
            else if (down < thumb() + 10) row -= page;
            else row += page;
        }
        row = std::clamp(row, 0, last);
        return true;
    }
    constexpr void release() { up_held = down_held = thumb_held = false; }
};

}  // namespace d2d::rules
