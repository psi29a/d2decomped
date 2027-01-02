// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-sources: apps/d2d/input/touch/flick.cpp apps/d2d/input/touch/gestures.cpp apps/d2d/input/touch/input.cpp apps/d2d/input/touch/layout.cpp
// test-includes: apps/d2d
// Holds distinguish taps, can keep a target, and dispatch only when ready.
#include "input/gamepad_map.hpp"
#include "input/touch/feedback.hpp"
#include "input/touch/gestures.hpp"
#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"

#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    using d2d::client::touch::HoldGesture;
    HoldGesture hold;
    hold.begin(7, 1000);
    assert(!hold.update(1299));
    assert(hold.update(1300));
    assert(hold.update(1301));
    hold.clear();
    assert(!hold.update(2000));
    hold.begin(-2, 2000); // mouse-backed touch uses -2 as its owner
    assert(!hold.update(2299));
    assert(hold.update(2300));
    hold.clear();
    hold.begin(8, UINT32_MAX - 100);
    assert(hold.update(199)); // elapsed time wraps safely
    hold.clear();
    assert(!hold.update(500));
    hold.begin(9, 1190);              // it landed late in a slow frame, 1000 to 1200: held since it landed, not since the frame
    assert(!hold.update(1200) && !hold.update(1489) && hold.update(1490));
    hold.clear();

    using namespace d2d::client;
    const auto box = touch::layout_boxes().skill(0);
    const float x = box.x + box.width / 2, y = box.y + box.height / 2;
    const touch::Target spell{ 42, 11, 3.f, 0.f, false, true };
    touch::Input input;
    touch::SkillHold skill;

    input.event(7, touch::Phase::Down, x, y, spell);
    assert(input.owns_skill(7));
    skill.begin(7, 1000, spell.unit, 1.f, 0.f);
    assert(!skill.dispatch(1299, true, 40));
    assert(skill.release_casts());
    input.event(7, touch::Phase::Up, x, y);
    assert(!input.owns_skill(7) && input.casts.size() == 1);
    assert(input.casts.front().unit == spell.unit);
    input.frame();

    input.event(-2, touch::Phase::Down, x, y, spell);
    input.event(8, touch::Phase::Down, x, y, spell);
    assert(input.owns_skill(-2) && !input.owns_skill(8));
    skill.begin(-2, 2000, spell.unit, 1.f, 0.f);
    const pad::Aim aim{ 8.f, 10.f };
    const std::array foes{ pad::Candidate{ 12, 1.f, 0.f }, pad::Candidate{ 11, 7.f, 0.f } };
    skill.resolve(input.preview, 0, 0, foes, aim);
    assert(input.preview.valid && input.preview.unit == 11); // Keep the live target even when another closes in.
    skill.steer(2.f, 1.f);
    skill.resolve(input.preview, 0, 0, foes, aim);
    assert(input.preview.unit == 11); // Dragging does not break an eligible lock.
    assert(skill.dispatch(2300, true, 40));
    assert(skill.sent_to == 11);
    assert(!skill.dispatch(2301, true, 40)); // Rendering frames cannot resend a pending command.
    assert(!skill.dispatch(2340, false, 40)); // Busy or cooling down.
    assert(skill.dispatch(2380, true, 40));
    assert(!skill.release_casts());

    const std::array survivors{ pad::Candidate{ 13, -1.f, 0.f }, pad::Candidate{ 12, 3.f, 0.f } };
    skill.resolve(input.preview, 0, 0, survivors, aim);
    assert(input.preview.valid && input.preview.unit == 12); // Reacquire in the same direction.
    assert(!skill.dispatch(2499, true, 160)); // Remote sends leave time for the view to arrive.
    assert(skill.dispatch(2540, true, 160));
    assert(skill.sent_to == 12);
    skill.resolve(input.preview, 9.f, 8.f, {}, aim);
    assert(input.preview.valid && input.preview.unit == -1 && input.preview.x == 11.f && input.preview.y == 9.f);
    assert(skill.dispatch(2700, true, 160)); // Keep casting along the drag when the last enemy dies.
    skill.steer(-3.f, 0.f);
    skill.resolve(input.preview, 7.f, 4.f, {}, aim);
    assert(input.preview.x == 4.f && input.preview.y == 4.f);
    assert(skill.dispatch(2860, true, 160));
    input.event(8, touch::Phase::Up, x, y);
    assert(input.owns_skill(-2) && input.casts.empty());
    if (!skill.release_casts()) input.consume_release();
    input.event(-2, touch::Phase::Up, x, y);
    assert(!input.owns_skill(-2) && input.casts.empty());
    skill.clear();
    assert(!skill.dispatch(3000, true, 40));

    skill.begin(7, 3000, -1, 1.f, 0.f);
    touch::Target attack{ 0, -1, 0.f, 0.f, true, true };
    skill.resolve(attack, 5.f, 6.f, {}, aim);
    assert(attack.valid && attack.left && attack.unit == -1 && attack.x == 6.f && attack.y == 6.f);
    assert(skill.dispatch(3300, true, 40));
    skill.begin(7, 3400, -1, 1.f, 0.f);
    skill.restart(3600);                                  // the thumb moved: the wait starts over
    assert(!skill.dispatch(3800, true, 40) && skill.dispatch(3900, true, 40));
    skill.restart(3950);                                  // once begun, moving only steers
    assert(skill.dispatch(4000, true, 40));
    skill.clear();
    assert(skill.release_casts());

    const auto caster = touch::caster_target(77, 5.f, 6.f);
    input.event(7, touch::Phase::Down, x, y, caster, true);
    input.event(7, touch::Phase::Move, x - 35.f, y - 25.f);
    assert(input.aiming && !input.dragged && input.casts.empty());
    input.event(7, touch::Phase::Up, x - 35.f, y - 25.f);
    assert(input.casts.size() == 1);
    assert(input.casts[0].unit == -1 && !input.casts[0].left && input.casts[0].x == 5.f && input.casts[0].y == 6.f);
    input.frame();

    input.event(7, touch::Phase::Down, x, y, caster, true);
    skill.begin(7, 4000, -1, 0.f, 0.f, true);
    skill.resolve(input.preview, 7.f, 8.f, {}, aim);
    assert(input.preview.valid && input.preview.unit == -1 && input.preview.x == 7.f && input.preview.y == 8.f);
    assert(!skill.dispatch(4299, true, 40));
    assert(skill.dispatch(4300, true, 40)); // The empty field still permits the Nova.
    assert(!skill.dispatch(4301, true, 40));
    skill.resolve(input.preview, 10.f, 11.f, foes, aim);
    assert(input.preview.valid && input.preview.unit == -1 && !input.preview.left);
    assert(input.preview.x == 10.f && input.preview.y == 11.f && !skill.chases);
    assert(skill.dispatch(4340, true, 40));
    if (!skill.release_casts()) input.consume_release();
    input.event(7, touch::Phase::Up, x, y);
    assert(input.casts.empty()); // A hold already dispatched its cast.
    input.clear();
    input.event(7, touch::Phase::Down, x, y, spell, false, false, 5000);
    input.consume_release();
    input.event(7, touch::Phase::Up, x, y, {}, false, false, 5400);
    assert(input.casts.empty());
    assert(input.feedback.sample(0, 5400).kind == touch::FeedbackKind::Accepted);
    input.clear();
    input.event(7, touch::Phase::Down, x, y, spell, false, false, 6000);
    input.consume_release();
    input.event(7, touch::Phase::Up, -1, y, {}, false, false, 6400);
    assert(input.casts.empty());
    assert(input.feedback.sample(0, 6400).kind == touch::FeedbackKind::Cancelled);
    // A second finger's modal can consume the Get finger's release.
    // Clear both pending and already-activated pickup holds.
    for (const bool activated : { false, true }) {
        input.clear();
        input.event(7, touch::Phase::Down, x, y, spell, false, false, 7000);
        skill.begin(7, 7000, -1, 0.f, 0.f, true);
        hold.begin(8, 7000);
        if (activated) assert(hold.update(7300));
        std::int64_t ground_finger = 9;
        touch::cancel_modal_gestures(false, input, hold, skill, ground_finger);
        assert(ground_finger == 9);
        assert(hold.finger == 8 && hold.activated == activated && input.aiming);
        touch::cancel_modal_gestures(true, input, hold, skill, ground_finger);
        assert(ground_finger == -1);
        assert(hold.finger == -1 && !hold.activated && !hold.update(8000));
        assert(!input.aiming && !input.move_held() && input.casts.empty());
        assert(skill.finger == -1);
    }
    {   // An aimed blow begins once it has rested on one enemy, though the thumb still moves; on nobody, never.
        touch::SkillHold blow;
        blow.begin(3, 5000, -1, 1.f, 0.f);
        blow.engage(5010, 21);
        blow.engage(5120, 22);                                // another one: from the start
        blow.engage(5120 + touch::kEngageMs - 1, 22);
        assert(!blow.activated);
        blow.engage(5120 + touch::kEngageMs, 22);
        assert(blow.activated && blow.target == 22 && !blow.release_casts());
        touch::SkillHold nobody;
        nobody.begin(3, 5000, -1, 1.f, 0.f);
        nobody.engage(5000, -1);
        nobody.engage(5200, -1);
        assert(!nobody.activated);
    }
    {   // A held blow keeps its enemy while the thumb is still, wherever the hero's walk puts them; the thumb's own turn lets go.
        const pad::Aim held_aim{ .reach = 9.f, .sticky_reach = 11.f, .cone_cos = .8f, .steering = true, .sticky_cos = .7f, .angle_weight = 30.f };
        const auto turned = [](touch::SkillHold& blow, float degrees) { blow.steer(3.f * std::cos(degrees * .0174533f), 3.f * std::sin(degrees * .0174533f)); };
        touch::Target preview;
        touch::SkillHold blow;
        blow.begin(3, 5000, -1, 3.f, 0.f);
        blow.chases = true;
        std::vector<pad::Candidate> stood{ { 21, 6.f, 2.f } };
        blow.resolve(preview, 0.f, 0.f, stood, held_aim);
        assert(preview.unit == 21);
        blow.resolve(preview, 5.8f, .8f, stood, held_aim);          // a step away, and square to the thumb
        assert(preview.unit == 21 && preview.x == 6.f && preview.y == 2.f);
        stood.push_back({ 22, 5.5f, -4.f });                   // the thumb goes over to another
        turned(blow, -85.f);
        blow.resolve(preview, 5.8f, .8f, stood, held_aim);
        assert(preview.unit == 22);
        turned(blow, 170.f);                                  // and past them all
        blow.resolve(preview, 5.8f, .8f, stood, held_aim);
        assert(preview.unit == -1);
        // From straight on, half a right angle lets go, as ever.
        turned(blow, 0.f);
        const std::vector<pad::Candidate> ahead{ { 23, 4.f, 0.f } };
        blow.resolve(preview, 0.f, 0.f, ahead, held_aim);
        turned(blow, 40.f);
        blow.resolve(preview, 0.f, 0.f, ahead, held_aim);
        assert(preview.unit == 23);
        turned(blow, 50.f);
        blow.resolve(preview, 0.f, 0.f, ahead, held_aim);
        assert(preview.unit == -1);
    }
    {   // The stick has the hero once clearly over, not for a thumb that rests on it, and until it's well back.
        touch::Input stick;
        const auto place = touch::layout_boxes().move_visual;
        const auto over = [&](float amount) { stick.event(4, touch::Phase::Move, place.centre_x() + amount, place.centre_y()); return stick.judge_push(); };
        assert(!stick.judge_push());
        stick.event(4, touch::Phase::Down, place.centre_x(), place.centre_y());
        assert(!over(5.f) && !over(25.f) && over(30.f) && over(22.f) && !over(17.f) && !over(25.f) && over(-40.f) && stick.pushed());
        stick.event(4, touch::Phase::Up, place.centre_x() - 40.f, place.centre_y());
        assert(!stick.judge_push() && !stick.pushed());
    }
    {   // Walked off from a held blow: whom it goes on with is by the way walked; an aimed one keeps the thumb's.
        touch::SkillHold blow;
        blow.begin(3, 5000, 21, 1.f, 0.f);
        assert(!blow.struck && !blow.walked);
        assert(blow.dispatch(5300, true, 40) && blow.struck);
        blow.walk(0.f, 3.f, true);
        assert(blow.walked && blow.aim_x == 1.f && blow.aim_y == 0.f);
        blow.walk(0.f, 3.f, false);
        assert(blow.aim_x == 0.f && blow.aim_y == 3.f && blow.activated);
    }
    {   // The death screen: only a finger put down well after it came up goes on, as it lifts.
        using touch::Phase;
        touch::DeathTap death;
        assert(!death.event(1, Phase::Down, 100) && !death.event(1, Phase::Up, 150));
        assert(death.frame(true, 1000) && !death.frame(true, 1016) && !death.ready(1999));
        assert(!death.event(1, Phase::Up, 1100));                                             // down since the fight
        assert(!death.event(2, Phase::Down, 1900) && !death.event(2, Phase::Up, 2100));       // still tapping in it
        assert(!death.event(8, Phase::Down, 996) && !death.event(8, Phase::Up, 1050));        // put down just before the frame it came up in
        assert(death.ready(2000));
        assert(!death.event(3, Phase::Down, 2200) && !death.event(4, Phase::Up, 2210) && !death.event(3, Phase::Move, 2220));
        assert(death.event(3, Phase::Up, 2300) && !death.event(3, Phase::Up, 2310));
        assert(!death.event(5, Phase::Down, 2400) && !death.event(5, Phase::Cancel, 2450) && !death.held);
        assert(!death.event(7, Phase::Down, 2460, false) && !death.held);                     // beside Continue
        assert(!death.event(7, Phase::Down, 2470) && !death.event(7, Phase::Move, 2475, false) && !death.inside && !death.event(7, Phase::Up, 2480, false));   // slid off it
        assert(!death.frame(false, 2500) && !death.event(6, Phase::Down, 9000));
        assert(death.frame(true, 9000) && !death.ready(9500));                                // the next death waits again
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_holds: %s\n", error.what());
    return 1;
}
