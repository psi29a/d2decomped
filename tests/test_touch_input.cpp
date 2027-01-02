// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp
// Actual touch adapter: independent fingers, latched page/skill, safe cancellation.
#include "input/touch/feedback.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"
#include "skills/pad.hpp"

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

/**
 * Exercise independent touch ownership, page latching, safe cancellation and attack press/hold
 * edges, including the single-pointer owner.
 */
int main() try {
    using namespace d2d::client::touch;
    Input input;
    const auto field = layout_boxes();
    const float stick_x = field.move_visual.centre_x(), stick_y = field.move_visual.centre_y();
    const float skill_x = field.skill(0).centre_x(), skill_y = field.skill(0).centre_y();
    const float attack_x = field[kAttackButton].centre_x(), attack_y = field[kAttackButton].centre_y();
    const float page_x = field[kPage].centre_x(), page_y = field[kPage].centre_y();
    const Target fire{ 54, 7, 5, 6, false, true };
    // The knob is with the thumb from the first; the hero sets off a little further out and goes on till it's nearly back.
    input.event(1, Phase::Down, stick_x, stick_y);
    input.event(1, Phase::Move, stick_x + kStickStart - 1, stick_y);
    assert(input.move_x == 0 && input.knob_x > 0);
    input.event(1, Phase::Move, stick_x + kStickStart + 1, stick_y);
    assert(input.move_x == input.knob_x && input.move_x > 0 && input.tilt < .55f);
    input.event(1, Phase::Move, stick_x + kStickStop + 1, stick_y);
    assert(input.move_x > 0);
    input.event(1, Phase::Move, stick_x + kStickStop - 1, stick_y);
    assert(input.move_x == 0);
    input.event(1, Phase::Move, stick_x + kStickRuns, stick_y);
    assert(input.tilt == 1);
    // A thumb gone far takes the stick along: back by its radius and a little is the other way already.
    input.event(1, Phase::Move, stick_x + 200, stick_y);
    assert(std::abs(input.stick_x - (stick_x + 200 - kStickOuter)) < .01f && input.stick_y == stick_y && input.move_x == 1);
    input.event(1, Phase::Move, stick_x + 200 - kStickOuter - 20, stick_y);
    assert(input.move_x < 0);
    input.event(1, Phase::Up, stick_x, stick_y);
    input.event(1, Phase::Down, stick_x, stick_y);
    input.event(1, Phase::Move, stick_x + 65, stick_y);
    assert(input.move_x == 1 && input.move_y == 0);
    input.event(2, Phase::Down, skill_x, skill_y, fire);
    input.event(2, Phase::Move, skill_x + 32, skill_y - 30);
    assert(input.aiming && input.dragged && input.casts.empty());
    input.event(3, Phase::Down, page_x, page_y);
    input.event(3, Phase::Up, page_x, page_y);
    assert(input.alternate && input.move_x == 1 && input.preview.skill == 54);   // the skill in hand stays it
    input.event(2, Phase::Cancel, skill_x, skill_y - 80);
    assert(!input.aiming && input.casts.empty() && input.move_x == 1);
    input.event(2, Phase::Down, skill_x, skill_y, fire);
    input.event(2, Phase::Up, 380, 170);
    assert(input.casts.size() == 1 && input.casts[0].skill == 54); // however far the drag
    input.frame();
    for (const auto& [off_x, off_y] : { std::pair{ -1.f, 170.f }, std::pair{ 380.f, 600.f } }) {
        input.event(2, Phase::Down, skill_x, skill_y, fire);
        input.event(2, Phase::Up, off_x, off_y);
        assert(input.casts.empty()); // lifted off the screen
        assert(input.feedback.sample(0, 0).kind == FeedbackKind::Cancelled);
    }
    input.event(2, Phase::Down, skill_x, skill_y, fire);
    input.event(1, Phase::Up, stick_x + 65, stick_y);
    assert(input.aiming && input.casts.empty() && input.move_x == 0);
    input.event(2, Phase::Up, skill_x, skill_y);
    assert(input.casts.size() == 1 && input.casts[0].skill == 54 && input.casts[0].unit == 7);
    input.frame();
    input.event(1, Phase::Down, stick_x, stick_y);
    input.event(1, Phase::Move, stick_x + 45, stick_y);
    assert(input.move_held());
    input.release_finger(1);
    assert(!input.move_held() && input.move_x == 0 && input.move_y == 0);
    input.event(1, Phase::Down, stick_x, stick_y);
    input.event(1, Phase::Move, stick_x + 45, stick_y);
    input.event(2, Phase::Down, skill_x, skill_y, fire, true);
    assert(input.casts.empty()); // even self casts are cancellable until lift
    input.event(2, Phase::Cancel, skill_x, skill_y);
    assert(input.casts.empty() && input.move_x > 0);
    input.event(2, Phase::Down, skill_x, skill_y, fire);
    input.clear(); // a panel/focus change invalidates all pending gestures
    input.event(2, Phase::Up, skill_x, skill_y);
    assert(input.casts.empty() && input.move_x == 0 && !input.aiming);
    // The mouse stands in for a finger as -2, not as the no-finger sentinel.
    for (const std::int64_t finger : { std::int64_t(3), std::int64_t(-2) }) {
        input.clear();
        input.event(finger, Phase::Down, attack_x, attack_y);
        assert(input.attack_press && input.attack_down);
        input.frame();
        assert(!input.attack_press && input.attack_down);
        input.event(finger, Phase::Up, attack_x, attack_y);
        assert(!input.attack_down);
    }
    input.clear();
    assert(!chrome_hit(400, 300) && chrome_hit(skill_x, skill_y) && chrome_hit(stick_x, stick_y));
    layout_state.interact = true;
    const auto near_something = layout_boxes();
    assert(chrome_hit(near_something[kInteract].centre_x(), near_something[kInteract].centre_y()));   // Get is a control only while it's there
    layout_state.interact = false;
    for (int slot = 0; slot < kArcSkills; ++slot) assert(bind_slot_at(field, field.skill(slot).centre_x(), field.skill(slot).centre_y()) == slot);
    assert(bind_slot_at(field, attack_x, attack_y) == kAttackBind);
    assert(bind_slot_at(field, 400.f, 300.f) == -1);
    assert(touch_interface_visible(true, LastDevice::Touch));
    assert(!touch_interface_visible(true, LastDevice::Gamepad));
    assert(touch_hud_visible(true, LastDevice::Touch, false));
    assert(!touch_hud_visible(true, LastDevice::Gamepad, false));
    assert(!touch_hud_visible(true, LastDevice::MouseKeyboard, false));
    assert(!touch_hud_visible(true, LastDevice::Touch, true));
    assert(touch_owns_locomotion(LastDevice::Touch, 1, false));
    assert(touch_owns_locomotion(LastDevice::Touch, 0, true));
    assert(!touch_owns_locomotion(LastDevice::Gamepad, 1, true));
    const auto icon_at = centred_blit_origin({ 10.f, 20.f, 100.f, 80.f }, 40.f, 20.f);
    assert(std::abs(icon_at.first - 40.f) < 0.01f && std::abs(icon_at.second - 50.f) < 0.01f);
    const float attack_scale = fit_icon_scale(96.f, 96.f, 48.f, 48.f, 0.10f);
    assert(attack_scale > 1.5f && attack_scale < 1.7f);
    {
        const SnapGrid grid{ 400.f, 100.f, 29.f, 29.f, 10, 4, 2, 4 };
        int col = -8, row = -8;
        assert(snap_grid_cell(grid, 395.f, 160.f, col, row));
        assert(col == 0 && row >= 0 && row < 4);
        const auto snapped = snap_grid_point(grid, col, row);
        int col2 = -8, row2 = -8;
        assert(snap_grid_cell(grid, snapped.first, snapped.second, col2, row2) && col2 == col && row2 == row);
        assert(snap_grid_cell(grid, 680.f, 160.f, col, row) && col == grid.cols - grid.item_w);
        assert(!snap_grid_cell(grid, 200.f, 160.f, col, row));
    }
    assert(!item_dragged(10.f, 10.f, 12.f, 10.f));
    assert(item_dragged(10.f, 10.f, 10.f + kItemDragSlop + 1.f, 10.f));
    const auto sheet = make_item_sheet(true, true, false);
    assert(sheet.open && sheet.show_use && sheet.show_sell && !sheet.show_buy);
    assert(sheet.hit(sheet.use.x + 1.f, sheet.use.y + 1.f) == ItemAction::Use);
    assert(sheet.hit(sheet.confirm.x + 1.f, sheet.confirm.y + 1.f) == ItemAction::Confirm);
    assert(sheet.hit(sheet.cancel.x + 1.f, sheet.cancel.y + 1.f) == ItemAction::Cancel);
    const auto fill_sheet = make_item_sheet(true, false, false, true);
    assert(fill_sheet.show_fill && fill_sheet.show_use);
    assert(fill_sheet.hit(fill_sheet.fill.x + 1.f, fill_sheet.fill.y + 1.f) == ItemAction::Fill);
    const auto identify = make_confirm_sheet();
    assert(identify.open && identify.identifying_target && !identify.show_use);
    assert(identify.hit(identify.confirm.x + 1.f, identify.confirm.y + 1.f) == ItemAction::Confirm);
    assert(identify.hit(identify.use.x + 1.f, identify.use.y + 1.f) == ItemAction::None);
    assert(deliberate_double_tap(10.f, 10.f, 12.f, 11.f, 1000, 1250));
    assert(!deliberate_double_tap(10.f, 10.f, 12.f, 11.f, 1000, 1000 + kMoveDoubleTapMs + 1));
    assert(!deliberate_double_tap(10.f, 10.f, 10.f + kMoveTapSlop + 4.f, 10.f, 1000, 1200));
    input.clear();
    input.event(1, Phase::Down, stick_x, stick_y, {}, false, false, 3000);
    input.event(1, Phase::Up, stick_x, stick_y, {}, false, false, 3050);
    assert(!input.run_toggle);
    input.event(1, Phase::Down, stick_x + 2.f, stick_y + 1.f, {}, false, false, 3200);
    assert(input.run_toggle && input.move_held());
    input.clear();
    input.event(1, Phase::Down, stick_x, stick_y, {}, false, false, 4000);
    input.event(1, Phase::Move, stick_x + 60.f, stick_y, {}, false, false, 4100);
    input.event(1, Phase::Up, stick_x + 60.f, stick_y, {}, false, false, 4200);
    input.event(1, Phase::Down, stick_x + 60.f, stick_y, {}, false, false, 4300);
    assert(!input.run_toggle);
    input.clear();
    input.event(1, Phase::Down, stick_x, stick_y, {}, false, false, 6000);
    input.event(1, Phase::Move, stick_x + 60.f, stick_y, {}, false, false, 6050);
    input.event(1, Phase::Up, stick_x, stick_y, {}, false, false, 6100);
    input.event(1, Phase::Down, stick_x, stick_y, {}, false, false, 6200);
    assert(!input.run_toggle);
    input.clear();
    input.event(1, Phase::Down, stick_x, stick_y, {}, false, false, 5000);
    input.event(1, Phase::Up, stick_x, stick_y, {}, false, false, 5050);
    input.event(1, Phase::Down, stick_x, stick_y, {}, false, false, 5050 + kMoveDoubleTapMs + 40);
    assert(!input.run_toggle);
    input.clear();
    // A tap in the stick's area but off its resting place is the world's; on it, or dragged, or held, it isn't.
    const float open_x = field.move.x + field.move.width - 20.f, open_y = field.move.y + 20.f;
    const auto press = [&](float x, float y, float drag, std::uint32_t held_ms) {
        input.clear();
        input.event(1, Phase::Down, x, y, {}, false, false, 7000);
        assert(input.stick_x == x && input.stick_y == y);
        if (drag > 0) input.event(1, Phase::Move, x - drag, y, {}, false, false, 7010);
        input.event(1, Phase::Up, x, y, {}, false, false, 7000 + held_ms);
        return input.field_tap;
    };
    assert(press(open_x, open_y, 0.f, 80) && input.field_tap_x == open_x && input.field_tap_y == open_y);
    input.frame();
    assert(!input.field_tap);
    assert(!press(open_x, open_y, 60.f, 80) && !press(open_x, open_y, 0.f, 900) && !press(stick_x, stick_y, 0.f, 80));
    input.clear();
    input.event(1, Phase::Down, open_x, open_y, {}, false, false, 9000);
    input.event(1, Phase::Up, open_x, open_y, {}, false, false, 9050);
    input.event(1, Phase::Down, open_x, open_y, {}, false, false, 9200);
    assert(!input.run_toggle);   // two quick taps on a foe are two attacks
    input.clear();
    input.event(7, Phase::Down, attack_x, attack_y, {}, false, true);
    assert(input.destination == kAttackBind);
    input.frame();
    const Target attack_fire{ 54, 7, 5, 6, false, true };
    input.event(7, Phase::Down, attack_x, attack_y, attack_fire);
    assert(input.attack_down && input.aiming && !input.dragged);
    input.event(7, Phase::Move, attack_x - 90.f, attack_y - 90.f, attack_fire);
    assert(input.aiming && input.dragged);
    input.event(7, Phase::Up, attack_x - 90.f, attack_y - 90.f, attack_fire);
    assert(input.casts.size() == 1 && input.casts[0].skill == 54 && !input.attack_down);
    assert(!swipe_aims(false, true, false));
    assert(swipe_aims(true, true, true));
    assert(swipe_aims(true, false, false));
    assert(!swipe_aims(true, false, true));
    {
        using d2d::client::skillpad::bind_wheel_pick;
        using d2d::client::skillpad::bind_wheel_skill;
        using d2d::client::skillpad::kBindWheelRx;
        using d2d::client::skillpad::kBindWheelRy;
        using d2d::client::skillpad::kEmpty;
        const std::array ids{ 0, 6, 7, 8, 9, 54, 36, 42, 61 };
        const auto hub = bind_wheel_pick(0.f, 0.f, int(ids.size()), 0, 0);
        assert(!hub.hit && bind_wheel_skill(ids, hub) == kEmpty);
        const float angle = d2d::client::skillpad::wedge_center(5, 8);
        const auto late = bind_wheel_pick(std::cos(angle) * kBindWheelRx, std::sin(angle) * kBindWheelRy, int(ids.size()), 0, 0);
        assert(late.hit && late.index == 5 && bind_wheel_skill(ids, late) == 54);
        const auto none = bind_wheel_pick(40.f, 0.f, 0, 0, 0);
        assert(!none.hit);
    }
    // A globe's release must come from its owner, on the globe.
    GlobePress globe;
    const float life_x = field[kLife].centre_x(), life_y = field[kLife].centre_y();
    assert(globe.event(1, Phase::Down, life_x, life_y, field, 1000).button == -1);
    assert(globe.event(2, Phase::Up, life_x, life_y, field, 1050).button == -1 && globe.owns(1));
    assert(globe.event(1, Phase::Up, life_x, life_y, field, 1100).button == kLife);
    globe.event(1, Phase::Down, life_x, life_y, field, 2000);
    globe.event(1, Phase::Move, 0.f, 0.f, field, 2050);
    assert(globe.event(1, Phase::Up, life_x, life_y, field, 2100).button == -1);
    globe.event(1, Phase::Down, life_x, life_y, field, 3000);
    assert(globe.event(1, Phase::Cancel, life_x, life_y, field, 3050).button == -1 && !globe.owns(1));
    // Held, it opens the belt's columns: one taken by letting go on it, none by letting go elsewhere.
    const auto fan = belt_fan(field[kLife]);
    for (const int column : { 0, 3, -1 }) {
        globe.event(1, Phase::Down, life_x, life_y, field, 4000);
        globe.update(4200);
        assert(!globe.fan_open());
        globe.update(4300);
        assert(globe.fan_open());
        const float to_x = column < 0 ? life_x : fan[std::size_t(column)].centre_x(), to_y = column < 0 ? life_y : fan[std::size_t(column)].centre_y();
        globe.event(1, Phase::Move, to_x, to_y, field, 4400);
        assert(globe.column() == column);
        const auto tap = globe.event(1, Phase::Up, to_x, to_y, field, 4500);
        assert(tap.column == column && tap.button == (column < 0 ? -1 : int(kLife)) && !globe.fan_open());
    }
    input.globe_press.event(1, Phase::Down, life_x, life_y, field, 5000);
    input.clear();
    assert(!input.globe_press.owns(1));
    input.event(2, Phase::Down, skill_x, skill_y, fire, false, false, 100);
    assert(input.feedback.sample(0, 100).kind == FeedbackKind::Pressed);
    input.event(2, Phase::Cancel, 0, 0, {}, false, false, 150);
    assert(input.feedback.sample(0, 150).kind == FeedbackKind::Cancelled);
    input.clear();
    assert(!input.feedback.sample(0, 150).active);
    input.event(2, Phase::Down, skill_x, skill_y, {}, false, false, 500);
    input.event(2, Phase::Up, skill_x, skill_y, {}, false, false, 550);
    assert(input.casts.empty() && input.feedback.sample(0, 550).kind == FeedbackKind::Rejected);
    input.clear();
    input.event(2, Phase::Down, skill_x, skill_y, fire, false, false, 800);
    input.event(2, Phase::Up, skill_x, skill_y, {}, false, false, 850);
    assert(input.casts.size() == 1 && input.feedback.sample(0, 850).kind == FeedbackKind::Accepted);
    input.clear();
    // A page that opens lets go of the skill, not of the stick.
    const auto& stick = field.move_visual;
    input.event(1, Phase::Down, stick.centre_x(), stick.centre_y(), {}, false, false, 900);
    input.event(1, Phase::Move, stick.centre_x() + 60.f, stick.centre_y(), {}, false, false, 910);
    input.event(2, Phase::Down, skill_x, skill_y, fire, false, false, 920);
    input.clear_buttons();
    assert(input.moves(1) && input.move_x > 0.f && !input.owns_skill(2));
    input.clear();
    assert(!input.move_held() && input.move_x == 0.f);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_input: %s\n", error.what());
    return 1;
}
