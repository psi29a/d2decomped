// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// What a tap on the world means: the unit within a fingertip, the foe first, else the ground.
#include "input/touch/tap.hpp"

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>

int main() try {
    using namespace d2d::client::touch;
    assert(pick_tap(std::span<const TapSpot>{}, 100, 100) == -1);
    const std::array one{ TapSpot{ 400, 300, 60, true } };
    assert(pick_tap(one, 400, 300) == 0 && pick_tap(one, 400, 245) == 0);          // its feet, its head
    assert(pick_tap(one, 400 + kTapReach, 270) == 0 && pick_tap(one, 401 + kTapReach, 270) == -1);
    assert(pick_tap(one, 400, 301 + kTapReach) == -1);
    // The nearer of two, and the foe where it is close.
    const std::array two{ TapSpot{ 400, 300, 20, false }, TapSpot{ 430, 300, 60, false } };
    assert(pick_tap(two, 405, 295) == 0 && pick_tap(two, 428, 295) == 1);
    // Another player: only from a tap on them, and after anything else in reach.
    const std::array<TapSpot, 1> player{ TapSpot{ .x = 400, .y = 300, .height = 60, .player = true } };
    assert(pick_tap(player, 400, 270) == 0 && pick_tap(player, 400 + kPlayerReach, 270) == 0 && pick_tap(player, 401 + kPlayerReach, 270) == -1);
    const std::array<TapSpot, 2> beside{ TapSpot{ .x = 400, .y = 300, .height = 60, .player = true }, TapSpot{ .x = 400 + kTapReach, .y = 300, .height = 60 } };
    assert(pick_tap(beside, 400, 270) == 1 && pick_tap(beside, 399, 270) == 0);
    const std::array<TapSpot, 2> hostile{ TapSpot{ .x = 400, .y = 300, .height = 60, .foe = true, .player = true }, TapSpot{ .x = 400 + kTapReach, .y = 300, .height = 60 } };
    assert(pick_tap(hostile, 400, 270) == 1);                                      // even one who is a foe
    const std::array mixed{ TapSpot{ 400, 300, 20, false }, TapSpot{ 420, 300, 60, true } };
    assert(pick_tap(mixed, 407, 295) == 1);
    assert(pick_tap(mixed, 402, 295) == 0);                                       // right on the item: the item
    const std::array level{ TapSpot{ 390, 300, 0, false }, TapSpot{ 410, 300, 0, false } };
    assert(pick_tap(level, 400, 300) == 0);
    TapMark mark;
    assert(mark.phase(5) < 0.f);
    mark = { TapMeans::Walk, 1, 2, UINT32_MAX - 9u };
    assert(mark.phase(UINT32_MAX - 9u) == 0.f && mark.phase(165) == .5f && mark.phase(340) < 0.f);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_tap: %s\n", error.what());
    return 1;
}
