// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The fade from black after a warp in the loaded act (FUN_004654c0 -> FUN_004dbfe0, FUN_004dc000): who
// starts it, its alpha over the 500 ms, the software renderer's draw mode for that alpha (FUN_005128b0),
// and the box it covers.
#include <warp_fade.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::rules::warp_fade_starts;
    // FUN_004654c0: the own player, already in a room, its current skill without warp, the 0x15 flag set.
    static_assert(warp_fade_starts(true, true, false, 1));
    static_assert(!warp_fade_starts(false, true, false, 1));   // another unit
    static_assert(!warp_fade_starts(true, false, false, 1));   // no room yet
    static_assert(!warp_fade_starts(true, true, true, 1));     // Teleport, Dragon Flight
    static_assert(!warp_fade_starts(true, true, false, 0));    // flag 0 (the C->S 0x5f resync's)

    // FUN_004dc000: (deadline - now) * 0xff / 500, cleared once now passes the deadline.
    d2d::rules::WarpFade fade;
    assert(fade.alpha(1000) == 0);
    fade.start(1000);
    assert(fade.active && fade.started == 1000);
    assert(fade.alpha(1000) == 0xff);
    assert(fade.alpha(1001) == 254);         // 499 * 255 / 500 = 254.49
    assert(fade.alpha(1250) == 127);
    assert(fade.alpha(1499) == 0);           // 255 / 500
    assert(fade.alpha(1500) == 0 && fade.active);   // not past it yet
    assert(fade.alpha(1501) == 0 && !fade.active);
    // Started in the 500 ms before the 32-bit clock wraps: the same curve across the wrap.
    d2d::rules::WarpFade wrapping;
    wrapping.start(0xffffff00U);              // 256 ms before the wrap
    assert(wrapping.alpha(0xffffff00U) == 0xff);
    assert(wrapping.alpha(0xfffffffaU) == 127);   // 250 ms in
    assert(wrapping.alpha(6) == 121);         // 262 ms in, past the wrap: 238 * 255 / 500
    assert(wrapping.alpha(244) == 0 && wrapping.active);
    assert(wrapping.alpha(245) == 0 && !wrapping.active);

    // FUN_005128b0's buckets.
    using d2d::rules::warp_fade_mode;
    static_assert(warp_fade_mode(0xff) == 5 && warp_fade_mode(0xc0) == 5);
    static_assert(warp_fade_mode(0xbf) == 2 && warp_fade_mode(0x80) == 2);
    static_assert(warp_fade_mode(0x7f) == 1 && warp_fade_mode(0x40) == 1);
    static_assert(warp_fade_mode(0x3f) == 0 && warp_fade_mode(1) == 0);
    static_assert(warp_fade_mode(0) == -1);
    // Over the 500 ms: solid while 377 ms or more are left, then 75 / 50 / 25 % black.
    d2d::rules::WarpFade timed;
    timed.start(0);
    assert(warp_fade_mode(timed.alpha(123)) == 5 && warp_fade_mode(timed.alpha(124)) == 2);
    assert(warp_fade_mode(timed.alpha(249)) == 2 && warp_fade_mode(timed.alpha(250)) == 1);
    assert(warp_fade_mode(timed.alpha(374)) == 1 && warp_fade_mode(timed.alpha(375)) == 0);
    assert(warp_fade_mode(timed.alpha(498)) == 0 && warp_fade_mode(timed.alpha(499)) == -1);

    // The box: the world less the bottom 0x2f rows, the far edges clamped to the screen less one.
    constexpr auto whole = d2d::rules::warp_fade_box(800, 600, 0);
    static_assert(whole[0] == 0 && whole[1] == 0 && whole[2] == 799 && whole[3] == 553);
    constexpr auto right_open = d2d::rules::warp_fade_box(800, 600, 1);
    static_assert(right_open[0] == 0 && right_open[2] == 400);
    constexpr auto left_open = d2d::rules::warp_fade_box(800, 600, 2);
    static_assert(left_open[0] == 400 && left_open[2] == 799);
    static_assert(d2d::rules::warp_fade_box(640, 480, 0)[3] == 433);
    std::printf("test_warp_fade: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_warp_fade: %s\n", error.what());
    return 1;
}
