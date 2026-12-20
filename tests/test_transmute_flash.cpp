// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Cube's Transmute flash (FUN_0048a540, FUN_0048edf0 0x48f39d..): only the Horadric Staff and Khalim's
// Will start it; each draw shows the frame, stepping one at most once 71 ms have passed, and the 30th step
// stops it; the Cube's grid tint waits while frames 0..0xd show.
#include <transmute_flash.hpp>

#include <cassert>
#include <cstdint>
#include <exception>
#include <iostream>

int main() try {
    using d2d::rules::TransmuteFlash;
    assert(d2d::rules::transmute_flash_item("hst") && d2d::rules::transmute_flash_item("qf2"));
    assert(!d2d::rules::transmute_flash_item("qf1") && !d2d::rules::transmute_flash_item("msf") && !d2d::rules::transmute_flash_item("box"));
    TransmuteFlash flash;
    assert(flash.frame_at(5000) == -1 && !flash.holds_tint());
    std::uint32_t now = 1000;
    flash.start(now);
    assert(flash.holds_tint() && flash.frame_at(now) == 0 && flash.frame_at(now + 70) == 0);
    assert(flash.frame_at(now + 71) == 1);
    assert(flash.frame_at(now + 1000) == 2);           // one step a draw, however long since the last
    now += 1000;
    for (int frame = 3; frame <= TransmuteFlash::kLastHeldFrame; ++frame) { now += 71; assert(flash.frame_at(now) == frame); }
    assert(flash.holds_tint());
    now += 71;
    assert(flash.frame_at(now) == TransmuteFlash::kLastHeldFrame + 1 && !flash.holds_tint());
    for (int frame = TransmuteFlash::kLastHeldFrame + 2; frame < TransmuteFlash::kFrames; ++frame) { now += 71; assert(flash.frame_at(now) == frame); }
    now += 71;
    assert(flash.frame_at(now) == -1 && !flash.running);
    flash.start(now);
    flash.stop();                                       // the Cube closed (FUN_0048a050)
    assert(flash.frame_at(now + 71) == -1);
    std::cout << "OK: the Transmute flash's 30 frames, 71 ms apart, the tint held through 0xd\n";
    return 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
