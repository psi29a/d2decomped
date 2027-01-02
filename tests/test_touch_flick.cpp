// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp
// The flick for the second skill, the II button's slide, and what the game asks once the flick is learned.
#include "input/touch/flick.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>

int main() try {
    using namespace d2d::client::touch;
    viewport_width = 1300.f;
    const auto layout = layout_boxes();
    const auto& button = layout.skill(1);
    const auto& attack = layout[kAttackButton];
    const float x = button.centre_x(), y = button.centre_y();
    const float away = std::hypot(attack.centre_x() - x, attack.centre_y() - y);
    const float toward_x = (attack.centre_x() - x) / away, toward_y = (attack.centre_y() - y) / away;
    const Target first{ 38, 7, 1, 1, false, true }, other{ 54, -1, 2, 2, false, true };
    Input input;
    const auto press = [&](std::uint32_t now, SkillChoice second) { input.clear(); input.event(4, Phase::Down, x, y, first, false, false, now, second); };
    const auto along = [&](Phase phase, float length, std::uint32_t now) { input.event(4, phase, x + toward_x * length, y + toward_y * length, {}, false, false, now); };

    // A tap, and a slow drag the same way, are the first skill.
    press(1000, { other });
    along(Phase::Up, 5, 1080);
    assert(input.casts.size() == 1 && input.casts[0].skill == 38 && !input.dragged && input.flick_end == Input::FlickEnd::None);
    press(2000, { other });
    along(Phase::Move, 45, 2300);
    assert(input.dragged && !input.second_in_hand() && input.preview.skill == 38);
    along(Phase::Up, 60, 2400);
    assert(input.casts.back().skill == 38);
    // A quick one toward the attack button is the second; the drag then aims it from where it ended.
    press(3000, { other });
    along(Phase::Move, 40, 3090);
    assert(input.second_in_hand() && input.preview.skill == 54 && !input.dragged);
    along(Phase::Move, 60, 3150);                        // the thumb's run-out
    assert(!input.dragged);
    along(Phase::Move, 110, 3400);
    assert(input.dragged && input.origin_x == x + toward_x * 60);
    along(Phase::Up, 110, 3500);
    assert(input.casts.back().skill == 54 && input.flick_end == Input::FlickEnd::Cast && input.label.second && input.label.shown(3600) && !input.label.shown(4100));
    // Lifted at once, the whole flick in the lift.
    press(5000, { other });
    along(Phase::Up, 40, 5100);
    assert(input.casts.back().skill == 54);
    // Away from the attack button, or with no second skill, it's an aim.
    press(6000, { other });
    along(Phase::Move, -40, 6090);
    assert(!input.second_in_hand() && input.dragged);
    press(7000, {});
    along(Phase::Move, 40, 7090);
    assert(!input.second_in_hand() && input.dragged);
    // Timed by when the thumb moved: one slow frame makes neither a flick of a slide nor a slide of a flick.
    const auto stamped = [&](Phase phase, float length, std::uint32_t moved, std::uint32_t frame) { input.event_ms = moved; along(phase, length, frame); };
    input.event_ms = 7500;
    press(7500, { other });
    for (int step = 1; step <= 15; ++step) stamped(Phase::Move, float(step) * 16 * .02f * kMillimetre, 7500 + std::uint32_t(step) * 16, 7600);   // 20 mm a second
    assert(!input.second_in_hand());
    input.event_ms = 7800;
    press(7800, { other });
    stamped(Phase::Move, 20, 7840, 8000);
    stamped(Phase::Move, 40, 7880, 8000);
    assert(input.second_in_hand());
    // Quick to begin with, then slow: a slide.
    input.event_ms = 7900;
    press(7900, { other });
    for (int step = 1; step <= 9; ++step) stamped(Phase::Move, 14.f + float(step) * 1.2f, 7900 + std::uint32_t(step) * 16, 8050);
    assert(!input.second_in_hand());
    input.event_ms = 0;
    // Brought back to where it began, it casts nothing.
    press(8000, { other });
    along(Phase::Move, 40, 8090);
    along(Phase::Move, 3, 8500);
    assert(input.cancelling());
    along(Phase::Up, 3, 8600);
    assert(input.casts.empty() && input.flick_end == Input::FlickEnd::Missed && input.label.cancelled);
    // The second skill that takes no aim keeps none.
    press(9000, { other, true });
    along(Phase::Move, 40, 9090);
    along(Phase::Move, 140, 9500);
    assert(input.stationary && !input.dragged);

    // II: a tap is one cast, two quick ones keep it, the next puts the first set back.
    const auto& page = layout[kPage];
    const auto tap_page = [&](std::uint32_t now) {
        input.event(9, Phase::Down, page.centre_x(), page.centre_y(), {}, false, false, now);
        input.event(9, Phase::Up, page.centre_x(), page.centre_y(), {}, false, false, now + 40);
    };
    input = {};
    tap_page(1000);
    assert(input.alternate && input.alternate_once);
    input.event(4, Phase::Down, x, y, first, false, false, 2000);
    input.event(4, Phase::Up, x, y, {}, false, false, 2050);
    assert(input.casts.size() == 1 && !input.alternate);
    tap_page(3000);
    tap_page(3150);
    assert(input.alternate && !input.alternate_once);
    tap_page(5000);
    assert(!input.alternate);
    // Pressed and slid onto a skill: that slot's second one, cast by the lift; back on II, nothing.
    const auto slide_to = [&](float to_x, float to_y, std::uint32_t now) {
        const int slot = input.slide(9, to_x, to_y, now);
        if (slot >= 0) input.preview = other;
        input.event(9, Phase::Move, to_x, to_y, {}, false, false, now);
        return slot;
    };
    input = {};
    input.event(9, Phase::Down, page.centre_x(), page.centre_y(), {}, false, false, 1000);
    const auto& third = layout.skill(2);
    assert(slide_to(third.centre_x(), third.centre_y(), 1100) == 2 && input.second_in_hand() && input.pressed_button() == 2);
    input.event(9, Phase::Up, third.centre_x(), third.centre_y(), {}, false, false, 1200);
    assert(input.casts.size() == 1 && input.casts[0].skill == 54 && !input.alternate);
    input = {};
    input.event(9, Phase::Down, page.centre_x(), page.centre_y(), {}, false, false, 2000);
    assert(slide_to(third.centre_x(), third.centre_y(), 2100) == 2);
    assert(slide_to(page.centre_x(), page.centre_y(), 2200) == -1 && input.pressed_button() == -1);
    input.event(9, Phase::Up, page.centre_x(), page.centre_y(), {}, false, false, 2300);
    assert(input.casts.empty());

    // The question: at ten, once more at twenty, never in a fight; a way back at every step.
    using Ask = FlickLesson::Ask;
    FlickLesson lesson;
    assert(lesson.shows_word() && lesson.ask(true) == Ask::None);
    assert(!lesson.saves_now(true));
    auto fought = lesson;
    fought.cast();
    fought.cast();
    assert(!fought.saves_now(false) && fought.saves_now(true) && !fought.saves_now(true));   // once, after the fight
    for (int cast = 0; cast < 10; ++cast) lesson.cast();
    assert(!lesson.shows_word() && lesson.ask(false) == Ask::None && lesson.ask(true) == Ask::RemoveButton);
    lesson.answer(Ask::RemoveButton, false);
    assert(lesson.ask(true) == Ask::None);
    for (int cast = 0; cast < 10; ++cast) lesson.cast();
    assert(lesson.ask(true) == Ask::RemoveButton);
    auto twice = lesson;
    twice.answer(Ask::RemoveButton, false);
    for (int cast = 0; cast < 50; ++cast) twice.cast();
    assert(twice.ask(true) == Ask::None);
    lesson.answer(Ask::RemoveButton, true);
    assert(lesson.way == SecondSkills::Flick && lesson.undo_fights == 2);
    auto undone = lesson;
    undone.undo();
    assert(undone.way == SecondSkills::Both && undone.ask(true) == Ask::None);
    lesson.fight_over();
    lesson.fight_over();
    assert(lesson.undo_fights == 0);
    for (int miss = 0; miss < 5; ++miss) lesson.miss();
    assert(lesson.ask(true) == Ask::BringBack);
    lesson.answer(Ask::BringBack, true);
    assert(lesson.way == SecondSkills::Both && lesson.ask(true) == Ask::None);
    {   // A blow's aim, on the way from its middle to the thumb, all in millimetres from where the thumb landed.
        constexpr float kMm = kMillimetre;
        std::uint32_t now = 1000;
        SkillDrag blow;
        const auto move_to = [&](float across, float down) {
            now += 16;
            static_cast<void>(blow.move(500.f + across * kMm, 300.f + down * kMm, now));
            blow.point(500.f + across * kMm, 300.f + down * kMm, now);
            return std::atan2(300.f + down * kMm - blow.origin_y(), 500.f + across * kMm - blow.origin_x());
        };
        const auto drag = [&](float from_x, float from_y, float to_x, float to_y) {
            float aim = 0.f;
            for (int step = 1; step <= 10; ++step) aim = move_to(from_x + (to_x - from_x) * float(step) / 10.f, from_y + (to_y - from_y) * float(step) / 10.f);
            return aim;
        };
        const auto off = [](float got, float want) { return std::abs(std::remainder(got - want, 6.2831853f)); };
        const auto anew = [&] { blow.begin(500.f, 300.f, 500.f, 300.f, false, now); static_cast<void>(drag(0, 0, 9, 0)); now += 300; };
        anew();
        for (int step = 1; step <= 72; ++step) {               // round and round: the aim is where the thumb is, not where it's going
            const float turn = float(step) * 6.2831853f / 36.f;
            assert(off(move_to(9 * std::cos(turn), 9 * std::sin(turn)), turn) < .12f);
        }
        anew();
        assert(off(drag(9, 0, 0, 9), 1.5708f) < .12f);           // straight across to another place, as far out: that place
        anew();
        assert(off(drag(9, 0, 1, 0), 3.1416f) < .12f);           // a swipe back, ending in the middle: the way it went
        now += 300;
        assert(off(drag(1, 0, 1, 9), 1.5708f) < .12f);           // and another on from there
        anew();
        assert(off(drag(9, 0, 9, 11), 1.5708f) < .12f);          // a swipe down, ending further out
        now += 300;
        assert(off(move_to(9.3f, 11.f), 1.5708f) < .2f);            // the rested thumb keeps it
    }
    viewport_width = 800.f;
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_flick: %s\n", error.what());
    return 1;
}
