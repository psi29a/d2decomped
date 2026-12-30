// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The rate of a sequence with no UseAttackRate (Leap, Leap Attack): FUN_00623f50's last branch, AnimData speed x stat 69
// held to 15..175, no attack speed. tools/emu/leap_rate.py runs game.exe on the same cases.

#include <combat.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

// FUN_00623f50's last branch on known rates.
int main() try {
    using d2d::rules::other_rate_speed;
    assert(other_rate_speed(256, 100) == 256);          // a player's own 100
    assert(other_rate_speed(256, 50) == 128);           // chilled (-50)
    assert(other_rate_speed(256, -20) == 38);           // the floor, 15
    assert(other_rate_speed(256, 300) == 448);          // the cap, 175
    assert(other_rate_speed(208, 130) == 270);
    std::puts("OK: a leap's rate is stat 69's (FUN_00623f50)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_leap_rate: %s\n", error.what());
    return 1;
}
