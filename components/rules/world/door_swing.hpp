// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>

namespace d2d::rules {

// A door as the client shows it on its way between shut (mode 0) and open (2): the server jumps, the client swings
// (FUN_004bcde0, FUN_004bcb20, FUN_004bca90; tools/emu/door_swing.py). Opening is mode 1's frames up, a frame a client frame;
// shutting is mode 3's from its Start down to 0. A length of one frame isn't shown.
struct DoorFrames { int opening = 0, shutting = 0, shutting_start = 0; };      // Objects.txt FrameCnt1, FrameCnt3, Start3
struct DoorShow { int mode = 0, frame = -1; };                                  // frame -1: the mode's own animation
[[nodiscard]] constexpr DoorShow door_show(int mode, int was, std::uint32_t since_ms, DoorFrames frames) {
    const int step = int(since_ms / 40);
    if (mode == 2 && was == 0 && frames.opening != 1 && step < frames.opening) return { 1, step };
    if (mode == 0 && was == 2 && frames.shutting != 1 && step <= frames.shutting_start) return { 3, frames.shutting_start - step };
    return { mode, -1 };
}

}  // namespace d2d::rules
