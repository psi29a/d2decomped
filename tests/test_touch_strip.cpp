// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/strip.cpp
// The row of skills: sideways slides it, up, down or a rest takes the skill along, a tap does neither.
#include "input/touch/strip.hpp"

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using d2d::client::touch::StripDrag;
    using State = StripDrag::State;
    constexpr float kTop = 300.f, kFoot = 400.f, kRight = 900.f;
    const auto pressed = [] { StripDrag strip; strip.begin(500.f, 350.f, kTop, kFoot, kRight, 40.f, 1000); return strip; };
    auto tap = pressed();
    assert(tap.move(508.f, 344.f, 1100) == State::Pressed && tap.scroll() == 40.f);
    auto slide = pressed();
    assert(slide.move(470.f, 345.f, 1050) == State::Scrolls && slide.scroll() == 70.f);
    assert(slide.move(400.f, 290.f, 1900) == State::Scrolls && slide.scroll() == 140.f);   // a sweep that bows a little stays one
    auto lifted = pressed();
    assert(lifted.move(505.f, 330.f, 1050) == State::Carries && lifted.move(300.f, 350.f, 1100) == State::Carries && lifted.scroll() == 40.f);
    auto sideways = pressed();                               // to a button far off: level first, then out at the top
    assert(sideways.move(460.f, 335.f, 1050) == State::Scrolls && sideways.move(300.f, 250.f, 1200) == State::Carries && sideways.scroll() == 40.f);
    auto dropped = pressed();                                // the same downwards, from a row at the top
    assert(dropped.move(505.f, 372.f, 1050) == State::Carries);
    auto below = pressed();
    assert(below.move(560.f, 365.f, 1050) == State::Scrolls && below.move(700.f, 425.f, 1150) == State::Scrolls && below.move(800.f, 435.f, 1200) == State::Carries && below.scroll() == 40.f);
    auto level = pressed();                                  // to a button at the row's own height: past its end
    assert(level.move(600.f, 352.f, 1050) == State::Scrolls && level.move(890.f, 352.f, 1150) == State::Scrolls && level.move(905.f, 352.f, 1200) == State::Carries && level.scroll() == 40.f);
    auto rested = pressed();
    assert(rested.move(502.f, 350.f, 1000 + StripDrag::kLiftMs - 1) == State::Pressed && rested.move(502.f, 350.f, 1000 + StripDrag::kLiftMs) == State::Carries);
    rested.clear();
    assert(rested.state() == State::None);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_strip: %s\n", error.what());
    return 1;
}
