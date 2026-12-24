// SPDX-License-Identifier: GPL-3.0-or-later
// A vulture's height as a client draws it (FUN_004afce0; tools/emu/monster_burrow_swap.py).
#pragma once

#include <motion.hpp>

#include <cstdint>

namespace d2d::rules {

struct Flight {
    bool aloft = false;
    MotionRecord motion;
    std::uint32_t since = 0;

    void turn(bool rising, std::uint32_t now_ms) {
        if (rising == aloft) return;
        aloft = rising;
        const int height = -motion_draw(motion, int((now_ms - since) / 40u)).z;
        if (rising == (height != 0)) return;   // still coming down, or never left the ground
        motion = {};
        motion.position[2] = height;
        motion.velocity[2] = rising ? 2 : -8;
        motion.limit[2] = rising ? 160 : 0;
        motion.until_over = rising;
        since = now_ms;
    }
};

}  // namespace d2d::rules
