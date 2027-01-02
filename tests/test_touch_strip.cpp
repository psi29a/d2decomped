// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/strip.cpp
// The row of skills: sideways slides it, up, down or a rest takes the skill along, a tap does neither.
#include "input/touch/strip.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>

int main() try {
    using d2d::client::touch::StripDrag;
    using State = StripDrag::State;
    constexpr float kTop = 300.f, kFoot = 400.f, kRight = 900.f;
    const auto pressed = [] { StripDrag strip; strip.begin(500.f, 350.f, kTop, kFoot, kRight, 40.f, 1000); return strip; };
    struct Step { float x, y; std::uint32_t when; State state; };
    // The strip after these moves, each with what it's taken for.
    const auto moved = [&](std::initializer_list<Step> steps) {
        auto strip = pressed();
        for (const auto& step : steps) {
            const auto state = strip.move(step.x, step.y, step.when);
            assert(state == step.state);
        }
        return strip;
    };
    const auto tap = moved({ { 508.f, 344.f, 1100, State::Pressed } });
    assert(tap.scroll() == 40.f);
    const auto slide = moved({ { 470.f, 345.f, 1050, State::Scrolls } });
    assert(slide.scroll() == 70.f);
    const auto bowed = moved({ { 470.f, 345.f, 1050, State::Scrolls }, { 400.f, 290.f, 1900, State::Scrolls } });
    assert(bowed.scroll() == 140.f);                         // a sweep that bows a little stays one
    const auto lifted = moved({ { 505.f, 330.f, 1050, State::Carries }, { 300.f, 350.f, 1100, State::Carries } });
    assert(lifted.scroll() == 40.f);
    // To a button far off: level first, then out at the top.
    const auto sideways = moved({ { 460.f, 335.f, 1050, State::Scrolls }, { 300.f, 250.f, 1200, State::Carries } });
    assert(sideways.scroll() == 40.f);
    // The same downwards, from a row at the top.
    const auto dropped = moved({ { 505.f, 372.f, 1050, State::Carries } });
    const auto below = moved({ { 560.f, 365.f, 1050, State::Scrolls }, { 700.f, 425.f, 1150, State::Scrolls }, { 800.f, 435.f, 1200, State::Carries } });
    assert(dropped.scroll() == 40.f && below.scroll() == 40.f);
    // To a button at the row's own height: past its end.
    const auto level = moved({ { 600.f, 352.f, 1050, State::Scrolls }, { 890.f, 352.f, 1150, State::Scrolls }, { 905.f, 352.f, 1200, State::Carries } });
    assert(level.scroll() == 40.f);
    auto rested = moved({ { 502.f, 350.f, 1000 + StripDrag::kLiftMs - 1, State::Pressed }, { 502.f, 350.f, 1000 + StripDrag::kLiftMs, State::Carries } });
    rested.clear();
    assert(rested.state() == State::None);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_strip: %s\n", error.what());
    return 1;
}
