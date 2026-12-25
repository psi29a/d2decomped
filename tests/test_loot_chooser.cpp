// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/loot_chooser.cpp apps/d2d/input/loot_radial.cpp
#include "input/gamepad_map.hpp"
#include "input/loot_chooser.hpp"
#include "input/touch/input.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

int main() try {
    using namespace d2d::client;
    using touch::Phase;
    std::vector<LootChoice> items;
    for (int id = 0; id < 10; ++id) items.push_back({ 100 + id, "Item", { 255, 255, 255 } });
    LootChooser chooser;
    chooser.start(items, true);
    const auto box = LootChooser::list_box();
    const float x = box.x + 10.f, y = box.y + 10.f;
    assert(chooser.touch_event(1, Phase::Down, x, y) == -1);
    assert(chooser.touch_event(1, Phase::Up, x, y) == 100);
    assert(chooser.touch_event(1, Phase::Down, x, y + 100.f) == -1);
    assert(chooser.touch_event(1, Phase::Move, x, y + 4.f) == -1);
    assert(chooser.touch_event(1, Phase::Up, x, y + 4.f) == -1);
    assert(chooser.scroll == 2);
    assert(chooser.touch_event(1, Phase::Down, x, y) == -1);
    assert(chooser.touch_event(1, Phase::Cancel, x, y) == -1);
    assert(chooser.touch_event(1, Phase::Up, x, y) == -1);
    assert(chooser.touch_event(1, Phase::Down, x, y) == -1);
    assert(chooser.touch_event(2, Phase::Up, x, y) == -1);
    assert(chooser.touch_event(1, Phase::Up, x, y) == 102);
    assert(chooser.touch_event(-2, Phase::Down, x, y) == -1);
    assert(chooser.touch_event(-2, Phase::Move, x + 20.f, y) == -1);
    assert(chooser.touch_event(-2, Phase::Up, x, y) == -1); // horizontal drag stays cancelled
    assert(chooser.touch_event(1, Phase::Down, x - 20.f, y) == -1);
    assert(chooser.touch_event(1, Phase::Up, x, y) == -1); // cannot enter a row from outside
    chooser.clear();
    assert(!chooser.open && chooser.choices.empty());
    // 640x480 under a deep inset: four rows fit, and six choices scroll by two.
    touch::viewport_height = 480.f; touch::safe_inset.top = 100.f;
    const auto low = LootChooser::list_box();
    assert(LootChooser::list_rows() == 4 && low.y + low.height <= 480.f);
    chooser.start({ items.begin(), items.begin() + 6 }, true);
    const int pressed = chooser.touch_event(1, Phase::Down, low.x + 10.f, low.y + 180.f);
    const int swiped = chooser.touch_event(1, Phase::Up, low.x + 10.f, low.y + 10.f);
    assert(pressed == -1 && swiped == -1 && chooser.scroll == 2);
    touch::viewport_height = 600.f; touch::safe_inset.top = 0.f;
    chooser.clear();
    // A touch/focus handler may dismiss the controller chooser before pad routing.
    pad::Mapper mapper;
    pad::Sample held; held.lx = 1.f;
    const auto walking = mapper.step(held, pad::Context::Game, .016f);
    assert(walking.move_active);
    chooser.start(items, false);
    chooser.clear();
    chooser.clear(); // another handler must not erase the pending dismissal
    const bool closed = chooser.take_controller_close(), closed_again = chooser.take_controller_close();
    assert(closed && !closed_again);
    mapper.consume_until_neutral();
    const auto closing = mapper.step(held, pad::Context::Game, .016f);
    assert(!closing.move_active && !closing.skill_busy && !closing.click_down);
    const auto still_held = mapper.step(held, pad::Context::Game, .016f);
    assert(!still_held.move_active);
    (void)mapper.step({}, pad::Context::Game, .016f);
    const auto pushed_again = mapper.step(held, pad::Context::Game, .016f);
    assert(pushed_again.move_active);
    // The controller's wheel stays open while items leave it, their places empty, and closes on the last.
    chooser.start({ items.begin(), items.begin() + 3 }, false);
    chooser.keep([](int id) { return id != 101; });
    assert(chooser.open && chooser.choices.size() == 3 && chooser.radial.page_size() == 3 && chooser.radial.left() == 2);
    chooser.keep([](int) { return false; });
    const bool emptied = chooser.take_controller_close();
    assert(!chooser.open && emptied);
    chooser.start(std::move(items), true);
    chooser.clear();
    const bool touch_closed = chooser.take_controller_close();
    assert(!touch_closed);
    return 0;
} catch (const std::exception& error) { std::fprintf(stderr, "%s\n", error.what()); return 1; }
