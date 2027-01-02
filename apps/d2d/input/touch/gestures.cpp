// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/gestures.hpp"

#include "input/gamepad_map.hpp"
#include "input/touch/input.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

namespace d2d::client::touch {

bool HoldGesture::update(std::uint32_t now, std::uint32_t delay) {
    if (finger != -1 && now - started >= delay) activated = true;
    return activated;
}

void SkillHold::begin(std::int64_t owner, std::uint32_t now, int unit, float direction_x, float direction_y, bool centered) {
    clear();
    HoldGesture::begin(owner, now);
    target = unit;
    steer(direction_x, direction_y);
    at_caster = centered;
}

void SkillHold::steer(float direction_x, float direction_y) {
    aim_x = direction_x;
    aim_y = direction_y;
}

void SkillHold::engage(std::uint32_t now, int unit) {
    if (activated || cancelled) return;
    if (unit != engaged) { engaged = unit; engaged_since = now; }
    if (unit < 0 || now - engaged_since < kEngageMs) return;
    activated = true;
    target = unit;
}

std::vector<pad::Candidate> SkillHold::as_aimed(float x, float y, std::span<const pad::Candidate> foes) {
    std::vector<pad::Candidate> aimed(foes.begin(), foes.end());
    const float thumb = std::hypot(aim_x, aim_y);
    const auto kept = std::ranges::find(aimed, target, &pad::Candidate::id);
    if (thumb <= 0.f || kept == aimed.end() || held_for != target) return aimed;
    const float east = kept->x - x, south = kept->y - y, away = std::hypot(east, south), way_x = aim_x / thumb, way_y = aim_y / thumb;
    if (way_x * east + way_y * south >= held_x * east + held_y * south) {
        held_x = way_x;
        held_y = way_y;
    }
    // The thumb's turn counts twice, so another enemy beside this one is as easy to swing to as ever.
    const float once = std::max(0.f, held_x * way_x + held_y * way_y), turned = 2.f * once * once - 1.f;
    if (turned * away <= way_x * east + way_y * south) return aimed;
    const float aside = std::sqrt(std::max(0.f, 1.f - turned * turned));
    kept->x = x + away * (way_x * turned - way_y * aside);
    kept->y = y + away * (way_y * turned + way_x * aside);
    return aimed;
}

void SkillHold::resolve(Target& preview, float x, float y, std::span<const pad::Candidate> foes, const pad::Aim& aim) {
    if (at_caster) {
        preview = caster_target(preview.skill, x, y);
        target = -1;
        return;
    }
    const bool follows = chases && aim.steering;
    const int index = pad::pick_target(x, y, aim_x, aim_y, follows ? as_aimed(x, y, foes) : std::vector(foes.begin(), foes.end()), target, aim);
    target = index < 0 ? -1 : foes[std::size_t(index)].id;
    if (target < 0) held_for = -1;
    if (const float thumb = std::hypot(aim_x, aim_y); target >= 0 && target != held_for && thumb > 0.f) {
        held_for = target;
        held_x = aim_x / thumb;
        held_y = aim_y / thumb;
    }
    preview.unit = target;
    preview.x = index < 0 ? x + aim_x : foes[std::size_t(index)].x;
    preview.y = index < 0 ? y + aim_y : foes[std::size_t(index)].y;
    preview.valid = true;
}

bool SkillHold::dispatch(std::uint32_t now, bool ready, std::uint32_t interval) {
    if (!active(now) || !ready || (sent && now - sent_at < interval)) return false;
    sent = struck = true;
    sent_to = target;
    sent_at = now;
    return true;
}

void SkillHold::walk(float x, float y, bool aimed) {
    walked = true;
    if (aimed) return;
    steer(x, y);
    held_for = -1;
}

bool DeathTap::frame(bool shown, std::uint32_t now) {
    if (shown == shown_last) return false;
    *this = {};
    shown_last = shown;
    since = now;
    return shown;
}

bool DeathTap::event(std::int64_t owner, Phase phase, std::uint32_t now, bool on_button) {
    if (held && owner == finger) inside = on_button;
    if (phase == Phase::Down && !held && on_button && ready(now)) {
        held = inside = true;
        finger = owner;
    } else if (held && owner == finger && (phase == Phase::Up || phase == Phase::Cancel)) {
        held = false;
        return phase == Phase::Up && inside;
    }
    return false;
}

void cancel_modal_gestures(bool modal, Input& input, HoldGesture& pickup, SkillHold& skill, std::int64_t& ground_finger) {
    if (!modal) return;
    input.clear();
    pickup.clear();
    skill.clear();
    ground_finger = -1;
}

} // namespace d2d::client::touch
