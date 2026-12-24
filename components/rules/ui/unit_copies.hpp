// SPDX-License-Identifier: GPL-3.0-or-later
// The copies a client draws of a unit under Charge or Whirlwind (tools/emu/unit_copies.py).
#pragma once

#include <algorithm>
#include <cstdlib>
#include <vector>

namespace d2d::rules {

struct UnitCopy {
    int x = 0, y = 0;           // pixels off the unit
    int frames_back = 0;        // its frame, of the run's eight
    int facing = -1;            // of 64, -1 the unit's
    bool before = false;        // drawn under the unit
};

// FUN_004c9990: `held` copies fifteen pixels apart down the way it came, each a frame older than the last drawn, under
// it when it goes down the screen. (way_x, way_y) is its path's direction.
[[nodiscard]] inline std::vector<UnitCopy> charge_copies(int way_x, int way_y, int held) {
    const int across = (way_x - way_y) >> 1, down = (way_x + way_y) >> 2;
    const int longer = std::max(std::abs(across), std::abs(down)), shorter = std::min(std::abs(across), std::abs(down));
    const int length = std::max((2 * longer + shorter) / 2, 1);
    const int step_x = across * 15 / length, step_y = down * 15 / length;
    std::vector<UnitCopy> copies;
    for (int drawn = 1; drawn <= held; ++drawn) {
        const int steps = down >= 0 ? held - drawn + 1 : drawn;
        copies.push_back({ -steps * step_x, -steps * step_y, drawn, -1, down >= 0 });
    }
    return copies;
}

// FUN_004c9060: one under it a third of a turn on, one over it two.
[[nodiscard]] inline std::vector<UnitCopy> whirl_copies(int facing) {
    return { { 0, 0, 0, (facing + 0x15) & 0x3f, true }, { 0, 0, 0, (facing + 0x2a) & 0x3f, false } };
}

}  // namespace d2d::rules
