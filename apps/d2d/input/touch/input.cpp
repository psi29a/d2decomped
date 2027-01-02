// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/input.hpp"

#include "input/touch/feedback.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace d2d::client::touch {

void GlobePress::update(std::uint32_t now_ms) {
    if (owner_ != -1 && inside_ && (button_ == kLife || button_ == kMana) && now_ms - started_ >= kFanHoldMs) open_ = true;
}

GlobePress::Tap GlobePress::event(std::int64_t finger, Phase phase, float x, float y, const Layout& layout, std::uint32_t now_ms) {
    if (phase == Phase::Down && owner_ == -1) {
        const int button = button_at(layout, x, y);
        if (!takes(button)) return {};
        owner_ = finger;
        button_ = button;
        started_ = now_ms;
        globe_ = layout[button];
        return {};
    }
    if (finger != owner_) return {};
    if (phase == Phase::Cancel) { clear(); return {}; }
    if (!open_) {
        update(now_ms);                                  // before the thumb is judged to have left: it held first
        inside_ = inside_ && past_rim(globe_, x, y) < kButtonReach;
    }
    if (open_) {
        column_ = -1;
        const auto fan = belt_fan(globe_);
        float nearest = kButtonReach;
        for (std::size_t column = 0; column < fan.size(); ++column)
            if (const float past = past_rim(fan[column], x, y); past < nearest) { nearest = past; column_ = int(column); }
    }
    if (phase != Phase::Up) return {};
    const Tap tap = open_ ? Tap{ column_ >= 0 ? button_ : -1, column_ } : Tap{ inside_ ? button_ : -1, -1 };
    clear();
    return tap;
}

bool Input::track_skill(std::int64_t finger, float x, float y, std::uint32_t now_ms, bool lifted) {
    if (!owns_skill(finger)) return false;
    aim_x = x;
    aim_y = y;
    const auto moved_at = event_ms != 0 ? event_ms : now_ms;
    if (finger == page_) {
        if (slide_aims_) static_cast<void>(drag.move(x, y, moved_at));   // it can't be a flick
        dragged = slide_aims_ && !stationary && drag.dragged();
        return false;
    }
    const bool flicked = lifted ? drag.lift(x, y, moved_at) : drag.move(x, y, moved_at);
    if (flicked) {
        preview = second.target;
        stationary = second.still;
    }
    dragged = !stationary && drag.dragged();
    origin_x = drag.origin_x();
    origin_y = drag.origin_y();
    return flicked;
}

void Input::point_aim(std::uint32_t now_ms) {
    if (skill_ == page_ && !slide_aims_) return;
    drag.point(aim_x, aim_y, event_ms != 0 ? event_ms : now_ms);
    origin_x = drag.origin_x();
    origin_y = drag.origin_y();
}

int Input::slide(std::int64_t finger, float x, float y, std::uint32_t now_ms) {
    if (finger == -1 || finger != page_ || (skill_ != -1 && skill_ != finger)) return -1;
    const auto chrome = layout_boxes();
    const auto let_go = [&] {
        if (skill_ == finger) { feedback.release(std::size_t(skill_button_)); skill_ = -1; skill_button_ = -1; aiming = dragged = slide_aims_ = false; }
    };
    if (past_rim(chrome[kPage], x, y) < 0) { let_go(); return -1; }   // back on it: nothing in hand
    page_left_ = true;
    if (slide_aims_) return -1;
    const int slot = bind_slot_at(chrome, x, y);
    if (slot >= 0 && slot < kSkillButtons) {
        if (skill_ == finger && skill_button_ == slot) return -1;
        let_go();
        skill_ = finger;
        skill_button_ = slot;
        aiming = true;
        dragged = release_consumed_ = false;
        drag.begin(x, y, 0, 0, false, event_ms != 0 ? event_ms : now_ms);
        origin_x = aim_x = x;
        origin_y = aim_y = y;
        feedback.press(std::size_t(slot), now_ms);
        return slot;
    }
    if (skill_ != finger) return -1;
    const auto from_attack = [&](float at_x, float at_y) { return std::hypot(at_x - chrome[kAttackButton].centre_x(), at_y - chrome[kAttackButton].centre_y()); };
    const Box& button = chrome[skill_button_];
    if (from_attack(x, y) > from_attack(button.centre_x(), button.centre_y())) {   // off the arc's outer side: now it aims
        slide_aims_ = true;
        drag.aim_from(x, y);
        origin_x = x;
        origin_y = y;
    } else let_go();
    return -1;
}

bool Input::judge_push() {
    pushed_ = move_held() && std::hypot(move_x, move_y) >= (pushed_ ? kPushOver : kPushed);
    return pushed_;
}

void Input::release_finger(std::int64_t finger) {
    if (finger == attack_) feedback.release(kAttackButton);
    if (finger == skill_ && skill_button_ >= 0
        && feedback.sample(std::size_t(skill_button_), 0).kind == FeedbackKind::Pressed) feedback.release(std::size_t(skill_button_));
    if (globe_press.owns(finger)) globe_press.clear();
    if (finger == movement_) { movement_ = -1; move_x = move_y = 0; }
    if (finger == attack_) { attack_ = -1; attack_down = false; }
    if (finger == skill_) { skill_ = -1; skill_button_ = -1; aiming = false; }
    if (finger == page_) { page_ = -1; feedback.release(kPage); }
}

void Input::clear() {
    clear_buttons();
    movement_ = -1;
    move_x = move_y = 0;
    move_dragged_ = pushed_ = false;
}

void Input::clear_buttons() {
    globe_press.clear();
    feedback.reset();
    skill_ = attack_ = page_ = -1;
    skill_button_ = -1;
    release_consumed_ = page_left_ = slide_aims_ = false;
    aiming = dragged = attack_down = attack_press = false;
    casts.clear();
    destination = -1;
    run_toggle = field_tap = false;
    move_tap_ms_ = page_tap_ms_ = 0;
}

void Input::press_skill(std::int64_t finger, int button, float x, float y, const Layout& layout, const Target& target, bool immediate, const SkillChoice& other, std::uint32_t now_ms) {
    skill_ = finger;
    skill_button_ = button;
    aiming = true;
    dragged = release_consumed_ = slide_aims_ = false;
    stationary = immediate;
    preview = target;
    second = other;
    const Box& attack = layout[kAttackButton];
    drag.begin(x, y, attack.centre_x(), attack.centre_y(), button != kAttackButton && other.target.valid, event_ms != 0 ? event_ms : now_ms);
    origin_x = aim_x = x;
    origin_y = aim_y = y;
}

void Input::lift_skill(float x, float y, std::uint32_t now_ms) {
    const bool by_flick = drag.flicked(), by_second = by_flick || skill_ == page_;
    const bool in_band = x >= 0 && x < viewport_width && y >= 0 && y < viewport_height;
    const bool cancelled = !in_band || (!release_consumed_ && drag.returned());
    const bool accepted = !cancelled && preview.valid;
    if (accepted && !release_consumed_) casts.push_back(preview);
    const auto button = std::size_t(skill_button_);
    feedback.release(button);
    feedback.pulse(button, cancelled ? FeedbackKind::Cancelled : accepted ? FeedbackKind::Accepted : FeedbackKind::Rejected, now_ms);
    if (by_flick) flick_end = accepted ? FlickEnd::Cast : FlickEnd::Missed;
    label = { preview.skill, by_second, cancelled, now_ms };
    if (accepted && alternate_once) alternate = alternate_once = false;
    skill_ = -1;
    skill_button_ = -1;
    aiming = false;
}

// A tap on II: the second set for one cast; two quick ones keep it up; one more puts the first back.
void Input::lift_page(std::uint32_t now_ms) {
    if (alternate && alternate_once && page_tap_ms_ > 0 && now_ms - page_tap_ms_ <= kMoveDoubleTapMs) alternate_once = false;
    else { alternate = !alternate; alternate_once = alternate; }
    page_tap_ms_ = now_ms;
}

void Input::take_stick(std::int64_t finger, float x, float y, std::uint32_t now_ms) {
    if (movement_ != -1) return;
    movement_ = finger;
    stick_x = x;
    stick_y = y;
    knob_x = knob_y = tilt = 0;
    move_down_ms_ = now_ms;
    move_dragged_ = false;
}

void Input::event(std::int64_t finger, Phase phase, float x, float y, Target target, bool immediate, bool editor, std::uint32_t now_ms, const SkillChoice& other) {
    const auto chrome = layout_boxes();
    if (phase == Phase::Cancel) {
        const int button = finger == skill_ ? skill_button_ : finger == attack_ ? int(kAttackButton) : -1;
        release_finger(finger);
        if (button >= 0) {
            feedback.release(std::size_t(button));
            feedback.pulse(std::size_t(button), FeedbackKind::Cancelled, now_ms);
        }
        return;
    }
    if (phase == Phase::Down) {
        const int button = button_at(chrome, x, y);
        if (editor) {
            if (button == kPage) { alternate = !alternate; alternate_once = false; }
            else destination = bind_slot_at(chrome, x, y);
            return;
        }
        if (button == kPage) {
            if (page_ != -1) return;
            page_ = finger;
            page_left_ = false;
            feedback.press(kPage, now_ms);
        } else if (button == kAttackButton && attack_ == -1) {
            attack_ = finger;
            attack_press = attack_down = true;
            if (skill_ == -1 && (target.valid || target.skill >= 0)) press_skill(finger, button, x, y, chrome, target, immediate, {}, now_ms);
            feedback.press(kAttackButton, now_ms);
        } else if (button >= 0 && button < kSkillButtons && skill_ == -1) {
            press_skill(finger, button, x, y, chrome, target, immediate, other, now_ms);
            feedback.press(std::size_t(button), now_ms);
        } else if (button < 0 && chrome.move.contains(x, y) && movement_ == -1) {
            const bool second_tap = now_ms > 0 && chrome.move_visual.contains(x, y) && move_tap_ms_ > 0
                && deliberate_double_tap(move_tap_x_, move_tap_y_, x, y, move_tap_ms_, now_ms);
            if (second_tap) { run_toggle = true; move_tap_ms_ = 0; }
            take_stick(finger, x, y, now_ms);
        }
    }
    if (finger == movement_) {
        if (phase == Phase::Up) {
            const float dist = std::hypot(x - stick_x, y - stick_y);
            const bool short_tap = !move_dragged_ && dist <= kMoveTapSlop
                && (now_ms == 0 || move_down_ms_ == 0 || (now_ms >= move_down_ms_ && now_ms - move_down_ms_ <= kMoveDoubleTapMs));
            if (short_tap && now_ms > 0) { move_tap_ms_ = now_ms; move_tap_x_ = x; move_tap_y_ = y; }
            else move_tap_ms_ = 0;
            if (short_tap && !chrome.move_visual.contains(x, y)) { field_tap = true; field_tap_x = x; field_tap_y = y; }
            movement_ = -1;
            move_x = move_y = 0;
            move_dragged_ = false;
        } else {
            const float dx = x - stick_x, dy = y - stick_y;
            const float length = std::hypot(dx, dy), least = move_x != 0.f || move_y != 0.f ? kStickStop : kStickStart;
            if (length > kMoveTapSlop) move_dragged_ = true;
            knob_x = dx / std::max(length, kStickFull);
            knob_y = dy / std::max(length, kStickFull);
            move_x = length > least ? knob_x : 0.f;
            move_y = length > least ? knob_y : 0.f;
            tilt = std::min(1.f, length / kStickRuns);
            if (length > kStickOuter) {                      // the stick comes along, so turning back is as short a way as ever
                stick_x += dx * (1.f - kStickOuter / length);
                stick_y += dy * (1.f - kStickOuter / length);
            }
        }
    }
    if (finger == attack_ && phase == Phase::Up) {
        feedback.release(kAttackButton);
        if (finger != skill_) feedback.pulse(kAttackButton, FeedbackKind::Accepted, now_ms);
        attack_ = -1;
        attack_down = false;
    }
    if (finger == page_ && phase != Phase::Down) static_cast<void>(slide(finger, x, y, now_ms));   // the caller has put its skill in hand
    if (finger == skill_ && phase != Phase::Down) {
        static_cast<void>(track_skill(finger, x, y, now_ms, phase == Phase::Up));   // `preview` says it
        if (phase == Phase::Up) lift_skill(x, y, now_ms);
    }
    if (finger == page_ && phase == Phase::Up) {
        feedback.release(kPage);
        if (!page_left_) lift_page(now_ms);
        page_ = -1;
        slide_aims_ = false;
    }
}

} // namespace d2d::client::touch
