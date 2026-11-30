// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: devctl game
// test-sources: apps/d2d/lockstep.cpp
// test-includes: apps/d2d
// The virtual clock (lockstep.hpp): off, it is real time and changes nothing;
// --time-scale runs it faster with no pacing; --lockstep moves it only by
// `step`, 40 ms a frame, and draws no frame unless asked.
#include <lockstep.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>

using d2d::lockstep::advance;
using d2d::lockstep::pace;
using d2d::lockstep::skip_draw;

int main() {
    // Off: the game time is the real time, every frame drawn and paced.
    d2d::lockstep::clock() = {};
    for (std::uint32_t real = 0; real <= 1000; real += 16) {
        assert(advance(real) == real);
        assert(!skip_draw() && pace());
    }

    // Scaled x4: four times the real time, never paced, drawn every 100 real ms.
    d2d::lockstep::clock() = {};
    d2d::lockstep::clock().scale = 4.0;
    int drawn = 0;
    for (std::uint32_t real = 10; real <= 1000; real += 10) {
        assert(advance(real) == real * 4);
        assert(!pace());
        drawn += !skip_draw();
    }
    assert(drawn == 10);
    // Scaled x0.5: half, the half milliseconds carried.
    d2d::lockstep::clock() = {};
    d2d::lockstep::clock().scale = 0.5;
    for (std::uint32_t real = 1; real <= 101; ++real) assert(advance(real) == real / 2);

    // Lockstep: the time stands whatever the real time, no frame drawn.
    d2d::lockstep::clock() = {};
    d2d::lockstep::clock().lockstep = true;
    for (std::uint32_t real = 0; real < 500; real += 16) {
        assert(advance(real) == 0);
        assert(skip_draw() && pace());
    }
    // `step 3`: three frames of 40 ms, run unpaced and not drawn, then it stands again.
    d2d::lockstep::clock().pending = 3;
    for (std::uint32_t frame = 1; frame <= 3; ++frame) {
        assert(advance(500 + frame) == 40 * frame);
        assert(!pace() && skip_draw());
    }
    assert(advance(600) == 120 && pace() && d2d::lockstep::clock().stepped == 3);
    // `step 2 render` draws each step frame.
    d2d::lockstep::clock().pending = 2;
    d2d::lockstep::clock().render_steps = true;
    assert(advance(601) == 160 && !skip_draw());
    assert(advance(602) == 200 && !skip_draw());
    std::puts("test_lockstep: ok");
    return 0;
}
