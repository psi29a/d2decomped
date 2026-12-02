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

// FUN_00500480 before each draw: idle and hovered follow the mouse (FUN_005003a0's hit test), without a
// restart; the forward step becomes selected, and the back step hovered, once the frame shown reaches
// frames - 2, each from frame 0 and the tick now.
ClassAnimStep class_anim_step(ClassAnimState state, int frame, int frames, bool hovered) {
    if (state == kClassIdle || state == kClassHovered) return { hovered ? kClassHovered : kClassIdle, false };
    if (state == kClassForward && frame >= frames - 2) return { kClassSelected, true };
    if (state == kClassBack && frame >= frames - 2) return { kClassHovered, true };
    return { state, false };
}

}  // namespace d2d::rules
