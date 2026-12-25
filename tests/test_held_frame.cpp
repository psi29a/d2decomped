// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The frame a missile that doesn't loop shows (FUN_004d30c0: FUN_00621310 only while FUN_006217c0 is 0): it plays once
// and holds. The expected frames step the counter by hand, as those two do.

#include <missiles.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

// Steps the counter as the two functions do and compares each tick, at rates that divide the length and that don't.
int main() try {
    constexpr int kLen = 10;
    for (const int rate : { 128, 256, 300, 512, 768 }) {
        int counter = 0;
        for (int tick = 0; tick < 300; ++tick) {
            assert(d2d::rules::held_frame(tick, kLen, rate) == counter / 256);
            if (counter + rate < kLen * 256) counter += rate;
        }
    }
    assert(d2d::rules::held_frame(9, kLen, 256) == 9 && d2d::rules::held_frame(10, kLen, 256) == 9);   // not back to 0
    assert(d2d::rules::held_frame(5, 0, 256) == 0 && d2d::rules::held_frame(5, kLen, 0) == 0);
    std::puts("OK: a missile that doesn't loop holds its last frame");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_held_frame: %s\n", error.what());
    return 1;
}
