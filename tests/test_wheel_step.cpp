// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The wheel's steps in a game (0x44c400).
#include <wheel.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    float sum = 0;
    const int one = d2d::rules::wheel_step(sum, 1.f), fast = d2d::rules::wheel_step(sum, 3.f), back = d2d::rules::wheel_step(sum, -2.f);
    assert(one == 1 && fast == 1 && back == -1 && sum == 0.f);
    const int part = d2d::rules::wheel_step(sum, 0.5f), other_way = d2d::rules::wheel_step(sum, -0.75f), more = d2d::rules::wheel_step(sum, -0.75f);
    assert(part == 0 && other_way == 0 && more == -1 && sum == 0.f);
    const int first = d2d::rules::wheel_step(sum, 0.6f), second = d2d::rules::wheel_step(sum, 0.6f), third = d2d::rules::wheel_step(sum, 0.6f);
    assert(first == 0 && second == 1 && third == 0);         // the 0.2 past it isn't kept
    std::puts("test_wheel_step: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_wheel_step: %s\n", error.what());
    return 1;
}
