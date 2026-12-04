// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <algorithm>
#include <vector>

namespace d2d::rules {

// The client's mark on an item it just asked to use (FUN_00487740 -> FUN_004c21f0): a stat list of flags 2,
// state 0x36, its +0x18 = 0xc. While it's on, a right-click on the item does nothing (FUN_004c2240 reports it)
// and the grid draws the item red (FUN_004839d0). FUN_00480810 counts it down once a client frame
// (FUN_00627460 with 0: -1 a frame, gone below 1), so it's on for the 12 frames after the use.
inline constexpr int kUseMarkFrames = 0xc;

struct UseMark { int item = -1, frames = 0; };

// The item is marked: a use is refused, the grid's tint red.
constexpr bool use_marked(const std::vector<UseMark>& marks, int item) { return std::ranges::contains(marks, item, &UseMark::item); }

// A use asked (C->S 0x20, or the Cube opened): its mark goes on, unless one already is.
constexpr void use_mark(std::vector<UseMark>& marks, int item) {
    if (!use_marked(marks, item)) marks.push_back({ item, kUseMarkFrames });
}

// One client frame's countdown (FUN_00480810 -> FUN_00627460(unit, 0)).
constexpr void use_marks_frame(std::vector<UseMark>& marks) {
    for (auto& mark : marks) --mark.frames;
    std::erase_if(marks, [](const UseMark& mark) { return mark.frames < 1; });
}

}  // namespace d2d::rules
