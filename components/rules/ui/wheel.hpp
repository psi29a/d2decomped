// SPDX-License-Identifier: GPL-3.0-or-later
// The mouse wheel in a game (0x44c400): each turn adds to a sum, and a sum of a whole notch either way is one step, the sum
// starting over: two notches in one message are one step, and part of a notch isn't kept past it. The menus count notches.
#pragma once

namespace d2d::rules {

// The step `turn` (notches, up positive) brings: 1 up, -1 down, 0 none yet.
constexpr int wheel_step(float& sum, float turn) {
    sum += turn;
    if (sum < 1 && sum > -1) return 0;
    const int step = sum > 0 ? 1 : -1;
    sum = 0;
    return step;
}

}  // namespace d2d::rules
