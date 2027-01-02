// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp apps/d2d/input/touch/loot_wheel.cpp
// The drops round Get: one slide takes one, a lift where it opened leaves it open to tap, and more than eight turn the page.
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "input/touch/loot_wheel.hpp"

#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <exception>

int main() try {
    using namespace d2d::client::touch;
    using Kind = LootPick::Kind;
    const auto all = [](std::size_t) { return true; };
    layout_state.interact = true;
    struct Screen { float width; SafeInset inset; };
    for (const auto& screen : { Screen{ 1300, {} }, Screen{ 1304, { 92, 0, 92, 30 } }, Screen{ 1066, {} } }) {
        viewport_width = screen.width;
        safe_inset = screen.inset;
        const auto button = layout_boxes()[kInteract];
        assert(button.shown());
        for (const std::size_t count : { std::size_t(2), std::size_t(5), std::size_t(8), std::size_t(11) }) {
            LootWheel wheel;
            wheel.open(button, count, 7);
            assert(wheel.sliding() && wheel.places() == int(count > 8 ? 8 : count));
            for (int one = 0; one < wheel.places(); ++one) {     // whole on the screen, none over another
                const auto box = wheel.place(one);
                assert(box.x >= safe_inset.left && box.y >= 0.f && box.x + box.width <= viewport_width - safe_inset.right && box.y + box.height <= viewport_height && box.width >= 60.f);
                for (int two = one + 1; two < wheel.places(); ++two) {
                    const auto other = wheel.place(two);
                    assert(std::hypot(box.centre_x() - other.centre_x(), box.centre_y() - other.centre_y()) >= box.width);
                }
            }
            // One slide.
            const auto first = wheel.place(0);
            const auto along = wheel.event(7, Phase::Move, first.centre_x(), first.centre_y(), all);
            assert(along.kind == Kind::None && wheel.lit() == 0);
            const auto taken = wheel.event(7, Phase::Up, first.centre_x(), first.centre_y(), all);
            assert(taken.kind == Kind::Take && taken.index == 0);
        }
    }
    viewport_width = 1300.f;
    safe_inset = {};
    const auto button = layout_boxes()[kInteract];
    LootWheel wheel;
    wheel.open(button, 3, 7);
    const auto middle = wheel.centre();
    // Let go where it opened: nothing's taken. Tapped then, the middle takes all; a gone one's place takes nothing.
    const auto let_go = wheel.event(7, Phase::Up, middle.centre_x(), middle.centre_y(), all);
    assert(let_go.kind == Kind::None && !wheel.sliding());
    const auto last = wheel.place(2);
    const auto gone = [](std::size_t index) { return index != 2; };
    const auto pressed = wheel.event(8, Phase::Down, last.centre_x(), last.centre_y(), gone), lifted = wheel.event(8, Phase::Up, last.centre_x(), last.centre_y(), gone);
    assert(pressed.kind == Kind::None && lifted.kind == Kind::None);
    const auto down = wheel.event(8, Phase::Down, middle.centre_x(), middle.centre_y(), all), last_lift = wheel.event(8, Phase::Up, middle.centre_x(), middle.centre_y(), all);
    assert(down.kind == Kind::None && last_lift.kind == Kind::All);
    // Once a tap took one, the middle is one more, the best there is, and never all.
    wheel.open(button, 3, 7);
    static_cast<void>(wheel.event(7, Phase::Up, middle.centre_x(), middle.centre_y(), all));
    const auto best = wheel.place(0);
    static_cast<void>(wheel.event(8, Phase::Down, best.centre_x(), best.centre_y(), all));
    const auto one = wheel.event(8, Phase::Up, best.centre_x(), best.centre_y(), all);
    wheel.take_one_by_one();
    static_cast<void>(wheel.event(8, Phase::Down, middle.centre_x(), middle.centre_y(), all));
    const auto again = wheel.event(8, Phase::Up, middle.centre_x(), middle.centre_y(), all);
    assert(one.kind == Kind::Take && one.index == 0 && wheel.one_by_one() && again.kind == Kind::Next);
    // A cancelled finger takes nothing.
    const auto begun = wheel.event(9, Phase::Down, last.centre_x(), last.centre_y(), all), stopped = wheel.event(9, Phase::Cancel, last.centre_x(), last.centre_y(), all);
    assert(begun.kind == Kind::None && stopped.kind == Kind::None);
    // The eighth place turns to the rest, and back round to the first.
    wheel.open(button, 11, 7);
    static_cast<void>(wheel.event(7, Phase::Up, middle.centre_x(), middle.centre_y(), all));   // it only opens
    const auto turn = wheel.place(7);
    assert(wheel.turns(7) && !wheel.turns(6) && wheel.more() == 4);
    static_cast<void>(wheel.event(8, Phase::Down, turn.centre_x(), turn.centre_y(), all));      // asked by what's shown next
    const auto turned = wheel.event(8, Phase::Up, turn.centre_x(), turn.centre_y(), all);
    assert(turned.kind == Kind::None && wheel.index(0) == 7);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_loot_wheel: %s\n", error.what());
    return 1;
}
