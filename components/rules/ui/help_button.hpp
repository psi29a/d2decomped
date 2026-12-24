// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

namespace d2d::rules {

// The Help button by the right edge (FUN_00495180): its frame's left and bottom, its face's, the caption's middle and baseline.
struct HelpButton { int frame_left, frame_bottom, face_left, face_bottom, caption_middle, caption_baseline; };
[[nodiscard]] constexpr HelpButton help_button(int width, int height) {
    return { width - 0x4b, height - 0xa0, width - 0x48, height - 0xa4, width - 0x3a, height - 0xc5 };
}
// Where it takes a press and its release (FUN_004952b0, FUN_00495320), edges in.
[[nodiscard]] constexpr bool over_help_button(int x, int y, int width, int height) {
    return x >= width - 0x4b && x <= width - 0x28 && y >= height - 0xc4 && y <= height - 0xa0;
}

}  // namespace d2d::rules
