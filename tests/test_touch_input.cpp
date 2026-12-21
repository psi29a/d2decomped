// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// Actual touch adapter: independent fingers, latched page/skill, safe cancellation.
#include "input/touch/feedback.hpp"
#include "input/touch/input.hpp"
#include "skills/pad.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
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
    const auto initial = layout_boxes();
    const Target fire{ 54, 7, 5, 6, false, true };
    input.event(1, Phase::Down, 126, 462);
    input.event(1, Phase::Move, 191, 462);
    assert(input.move_x == 1 && input.move_y == 0);
    input.event(2, Phase::Down, 598, 530, fire);
    input.event(2, Phase::Move, 630, 500);
    assert(input.aiming && input.dragged && input.casts.empty());
    input.event(3, Phase::Down, initial.page.x + 20, initial.page.y + 20);
    assert(input.alternate && input.move_x == 1 && input.preview.skill == 54);
    input.event(2, Phase::Cancel, 610, 450);
    assert(!input.aiming && input.casts.empty() && input.move_x == 1);
    input.event(2, Phase::Down, 598, 530, fire);
    input.event(2, Phase::Up, 380, 170);
    assert(input.casts.size() == 1 && input.casts[0].skill == 54); // old cancel strip still casts
    input.frame();
    input.event(2, Phase::Down, 598, 530, fire);
    input.event(2, Phase::Up, -1, 170);
    assert(input.casts.empty()); // lift off the 800x600 band
    assert(input.feedback.sample(0, 0).kind == FeedbackKind::Cancelled);
    input.event(2, Phase::Down, 598, 530, fire);
    input.event(2, Phase::Up, 380, 600);
    assert(input.casts.empty());
    input.event(2, Phase::Down, 598, 530, fire);
    input.event(1, Phase::Up, 191, 462);
    assert(input.aiming && input.casts.empty() && input.move_x == 0);
    input.event(2, Phase::Up, 598, 530);
    assert(input.casts.size() == 1 && input.casts[0].skill == 54 && input.casts[0].unit == 7);
    input.frame();
    input.event(1, Phase::Down, 126, 462);
    input.event(1, Phase::Move, 171, 462);
    assert(input.move_held());
    input.release_finger(1);
    assert(!input.move_held() && input.move_x == 0 && input.move_y == 0);
    input.event(1, Phase::Down, 126, 462);
    input.event(1, Phase::Move, 171, 462);
    input.event(2, Phase::Down, 598, 530, fire, true);
    assert(input.casts.empty()); // even self casts are cancellable until lift
    input.event(2, Phase::Cancel, 598, 530);
    assert(input.casts.empty() && input.move_x > 0);
    input.event(2, Phase::Down, 598, 530, fire);
    input.clear(); // a panel/focus change invalidates all pending gestures
    input.event(2, Phase::Up, 598, 530);
    assert(input.casts.empty() && input.move_x == 0 && !input.aiming);
    input.event(3, Phase::Down, 736, 536);
    assert(input.attack_press && input.attack_down);
    input.frame();
    assert(!input.attack_press && input.attack_down);
    input.event(3, Phase::Up, 736, 536);
    assert(!input.attack_down);
    // Single-pointer adapters have a separate valid owner, not the no-finger sentinel.
    input.clear();
    input.event(-2, Phase::Down, 736, 536);
    assert(input.attack_down);
    input.event(-2, Phase::Up, 736, 536);
    assert(!input.attack_down);
    input.clear();
    input.event(-2, Phase::Down, 126, 462);
    input.event(-2, Phase::Move, 191, 462);
    assert(input.move_held() && input.move_x == 1);
    assert(!chrome_hit(400, 300));
    assert(!chrome_hit(200, 200));
    assert(chrome_hit(initial.interact.x + 20, initial.interact.y + 20, true)); // kInteract only blocks field taps when visible
    // layout_boxes positions depend on safe_inset and kUiScale only, not on pad_field().
    safe_inset = {};
    const auto field = layout_boxes();
    assert(std::abs(field.skills_bar.y - field.menu.y) < 1.f);
    assert(field.skills_bar.x >= field.menu.x + field.menu.width + ui_scale(kChipGap) - 1.f);
    assert(std::abs(field.quest.y - field.bind.y) < 1.f);
    assert(field.quest.y >= field.menu.y + field.menu.height + ui_scale(kChipGap) - 1.f);
    assert(std::abs(field.bind.x - field.skills_bar.x) < 1.f);
    assert(field.menu.y < 12.f);
    assert(field.move.contains(field.move_visual.x + field.move_visual.width * .5f, field.move_visual.y + field.move_visual.height * .5f));
    assert(field.menu.x < 20.f && field.done.x + field.done.width > 740.f);
    assert(field.attack.x + field.attack.width > 790.f && field.attack.y + field.attack.height > 590.f);
    assert(bind_slot_at(field, field.skills[0].x + 2.f, field.skills[0].y + 2.f) == 0);
    assert(bind_slot_at(field, field.skills[3].x + 2.f, field.skills[3].y + 2.f) == 3);
    assert(bind_slot_at(field, field.attack.x + 8.f, field.attack.y + 8.f) == kAttackBind);
    assert(bind_slot_at(field, 400.f, 300.f) == -1);
    const auto centre = [](Box box) { return std::pair{ box.x + box.width * .5f, box.y + box.height * .5f }; };
    const auto gap = [&](Box left, Box right) {
        const auto [left_x, left_y] = centre(left);
        const auto [right_x, right_y] = centre(right);
        return std::hypot(left_x - right_x, left_y - right_y) - left.width * .5f - right.width * .5f;
    };
    assert(gap(field.attack, field.page) >= 8.f);
    float skill_top = field.skills[0].y;
    for (const auto& skill : field.skills) {
        skill_top = std::min(skill_top, skill.y);
        assert(gap(field.attack, skill) >= 8.f);
        assert(gap(field.page, skill) >= 8.f);
        for (const auto& belt : field.belts) assert(gap(skill, belt) >= 8.f);
    }
    for (int i = 0; i < 4; ++i)
        for (int j = i + 1; j < 4; ++j) assert(gap(field.skills[std::size_t(i)], field.skills[std::size_t(j)]) >= 8.f);
    for (const auto& belt : field.belts) {
        assert(belt.x >= 0.f && belt.y >= 0.f);
        assert(belt.x + belt.width <= 800.f && belt.y + belt.height <= 600.f);
        assert(belt.y + 1.f >= field.map.y + field.map.height);
        assert(belt.x + belt.width > 400.f);
    }
    (void)skill_top;
    assert(std::abs(field.belts[0].x - field.belts[2].x) < 1.f);
    assert(std::abs(field.belts[1].x - field.belts[3].x) < 1.f);
    assert(field.belts[1].x >= field.belts[0].x + field.belts[0].width - 1.f);
    assert(std::abs(field.belts[0].y - field.belts[1].y) < 1.f);
    const float chip_h = ui_scale(kChipSize);
    const float gap_bars = bar_gap();
    assert(gap_bars >= 0.25f * chip_h && gap_bars <= 0.5f * chip_h);
    assert(field.quest_track.y + 1.f >= field.bind.y + field.bind.height + gap_bars + kBarBlockH);
    assert(std::abs(field.belts[1].x - (field.belt_more.x - ui_scale(kBeltSize) - ui_scale(kBeltGap))) < 1.f);
    const auto overlap = [](Box left, Box right) {
        return left.x < right.x + right.width && right.x < left.x + left.width && left.y < right.y + right.height && right.y < left.y + left.height;
    };
    assert(!overlap(field.map, field.belts[1]));
    assert(!overlap(field.map, field.belts[3]));
    assert(chip_hit(field.menu.x + 2.f, field.menu.y + 2.f));
    assert(chip_hit(field.bind.x + 2.f, field.bind.y + 2.f));
    assert(!chip_hit(field.move.x + 8.f, field.move.y + 8.f));
    assert(!chrome_hit(400, 80, false, false));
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
    input.clear();
    input.belt_expanded = true;
    input.event(4, Phase::Down, field.belts[0].x + 2.f, field.belts[0].y + 2.f, {}, false, false, 1000);
    assert(input.belt < 0 && !input.belt_quick && input.belt_armed == 0);
    input.event(4, Phase::Up, field.belts[0].x + 2.f, field.belts[0].y + 2.f, {}, false, false, 1010);
    input.event(5, Phase::Down, field.belts[0].x + 2.f, field.belts[0].y + 2.f, {}, false, false, 1200);
    assert(input.belt == 0 && input.belt_quick);
    input.frame();
    input.event(6, Phase::Down, field.belts[1].x + 2.f, field.belts[1].y + 2.f, {}, false, false, 2000);
    assert(input.belt < 0 && !input.belt_quick && input.belt_armed == 1);
    input.clear();
    input.event(9, Phase::Down, field.done.x + 2.f, field.done.y + 2.f);
    assert(input.done);
    input.frame();
    input.alternate = false;
    input.event(8, Phase::Down, field.page.x + 2.f, field.page.y + 2.f);
    assert(input.alternate);
    assert(deliberate_double_tap(10.f, 10.f, 12.f, 11.f, 1000, 1250));
    assert(!deliberate_double_tap(10.f, 10.f, 12.f, 11.f, 1000, 1000 + kMoveDoubleTapMs + 1));
    assert(!deliberate_double_tap(10.f, 10.f, 10.f + kMoveTapSlop + 4.f, 10.f, 1000, 1200));
    assert(tree_learn_confirm().contains(20.f, 500.f) && tree_learn_cancel().contains(140.f, 500.f));
    assert(!tree_learn_confirm().contains(140.f, 500.f));
    assert(tree_preview_chrome_hit(20.f, 500.f, true, false));
    assert(tree_preview_chrome_hit(140.f, 500.f, true, false));
    assert(tree_preview_chrome_hit(20.f, 560.f, false, true));
    assert(!tree_preview_chrome_hit(400.f, 300.f, true, true));
    input.clear();
    const float stick_x = field.move.x + 40.f, stick_y = field.move.y + 40.f;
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
    input.event(7, Phase::Down, field.attack.x + 8.f, field.attack.y + 8.f, {}, false, true);
    assert(input.destination == kAttackBind);
    input.frame();
    const Target attack_fire{ 54, 7, 5, 6, false, true };
    input.event(7, Phase::Down, field.attack.x + 8.f, field.attack.y + 8.f, attack_fire);
    assert(input.attack_down && input.aiming && !input.dragged);
    input.event(7, Phase::Move, field.attack.x - 40.f, field.attack.y - 40.f, attack_fire);
    assert(input.aiming && input.dragged);
    input.event(7, Phase::Up, field.attack.x - 40.f, field.attack.y - 40.f, attack_fire);
    assert(input.casts.size() == 1 && input.casts[0].skill == 54 && !input.attack_down);
    assert(kBarBlockH >= 64.f);
    assert(field.quest_track.y + 1.f >= field.bind.y + field.bind.height + gap_bars + kBarBlockH);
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
    // Potion release must come from its owner and stay inside the original target.
    PotionPress potion;
    const float potion_x = field.healing.x + 20.f, potion_y = field.healing.y + 20.f;
    assert(potion.event(1, Phase::Down, potion_x, potion_y, field) == PotionButton::None);
    assert(potion.event(2, Phase::Up, potion_x, potion_y, field) == PotionButton::None && potion.owns(1));
    assert(potion.event(1, Phase::Up, potion_x, potion_y, field) == PotionButton::Healing);
    potion.event(1, Phase::Down, potion_x, potion_y, field);
    potion.event(1, Phase::Move, 0.f, 0.f, field);
    assert(potion.event(1, Phase::Up, potion_x, potion_y, field) == PotionButton::None);
    potion.event(1, Phase::Down, potion_x, potion_y, field);
    assert(potion.event(1, Phase::Cancel, potion_x, potion_y, field) == PotionButton::None && !potion.owns(1));
    input.potion_press.event(1, Phase::Down, potion_x, potion_y, field);
    input.belt_expanded = true;
    input.clear();
    assert(!input.potion_press.owns(1) && !input.belt_expanded);
    assert(!chrome_hit(field.belts[0].x + 2, field.belts[0].y + 2));
    assert(chrome_hit(field.belts[0].x + 2, field.belts[0].y + 2, false, true, true));
    input.event(2, Phase::Down, field.skills[0].x + 20, field.skills[0].y + 20, fire, false, false, 100);
    assert(input.feedback.sample(0, 100).kind == FeedbackKind::Pressed);
    input.event(2, Phase::Cancel, 0, 0, {}, false, false, 150);
    assert(input.feedback.sample(0, 150).kind == FeedbackKind::Cancelled);
    input.clear();
    assert(!input.feedback.sample(0, 150).active);
    input.event(2, Phase::Down, field.skills[0].x + 20, field.skills[0].y + 20, {}, false, false, 500);
    input.event(2, Phase::Up, field.skills[0].x + 20, field.skills[0].y + 20, {}, false, false, 550);
    assert(input.casts.empty() && input.feedback.sample(0, 550).kind == FeedbackKind::Rejected);
    input.clear();
    input.event(2, Phase::Down, field.skills[0].x + 20, field.skills[0].y + 20, fire, false, false, 800);
    input.event(2, Phase::Up, field.skills[0].x + 20, field.skills[0].y + 20, {}, false, false, 850);
    assert(input.casts.size() == 1 && input.feedback.sample(0, 850).kind == FeedbackKind::Accepted);
    input.clear();
    // Insets supported by the SDL mapping must keep all thumb targets separate.
    for (float inset : { 0.f, 20.f, 48.f }) {
        safe_inset = { inset, inset, inset, inset };
        const auto safe = layout_boxes();
        assert(!overlap(safe.move, safe.healing) && !overlap(safe.move, safe.mana));
        for (const auto& skill : safe.skills) {
            assert(!overlap(skill, safe.healing) && !overlap(skill, safe.mana));
            assert(skill.x >= inset && skill.y >= inset);
            assert(skill.x + skill.width <= 800.f - inset && skill.y + skill.height <= 600.f - inset);
        }
        assert(safe.belt_more.x + safe.belt_more.width <= 800.f - inset);
    }
    safe_inset = {};
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_input: %s\n", error.what());
    return 1;
}
