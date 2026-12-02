// SPDX-License-Identifier: GPL-3.0-or-later
#include "class_anim.hpp"

#include <algorithm>
#include <cstdint>

namespace d2d::rules {

// FUN_005005b0 after its draw: a frame lasts delay x 1000 / 25 ms from the state's start tick (+0x48). The
// forward and back steps (states 2, 4) stop on their last frame; the others loop over all but the last
// (% (frames - 1)). A DC6 of one frame, or a delay of 0, stays on frame 0.
int class_anim_frame(ClassAnimState state, std::uint32_t elapsed_ms, int frames, int delay) {
    if (delay <= 0 || frames <= 1) return 0;
    const auto shown = elapsed_ms / std::uint32_t(delay * 1000 / 25);
    if (state == kClassForward || state == kClassBack) return int(std::min<std::uint32_t>(shown, std::uint32_t(frames - 1)));
    return int(shown % std::uint32_t(frames - 1));
}

}  // namespace d2d::rules
