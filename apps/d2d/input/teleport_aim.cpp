// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/teleport_aim.hpp"

#include "input/touch/gestures.hpp"
#include "input/touch/input.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <utility>

namespace d2d::client {

std::pair<float, float> teleport_stick_drag(float x, float y, float magnitude) {
    const float amount = std::clamp(magnitude, 0.f, 1.f);
    return { x * amount * 185.f, y * amount * 125.f };
}

bool TeleportAim::matches(const touch::Target& current) const {
    return shown && displayed.valid && current.valid && displayed.skill == current.skill
        && std::hypot(displayed.x - current.x, displayed.y - current.y) < .01f;
}

Placing TeleportAim::place(bool down, std::uint32_t now_ms, float stick_x, float stick_y) {
    constexpr float kSpeed = 300.f;           // drag pixels a second at full tilt, two on the screen each
    const float seconds = std::min(float(now_ms - moved_ms) / 1000.f, .1f);
    moved_ms = now_ms;
    const bool tap = now_ms - pressed_ms < kTapMs;
    if (!down) return tap ? Placing::Tapped : Placing::Cast;
    if (tap) return Placing::Waiting;
    if (stick_x != 0 || stick_y != 0) {
        manual = true;
        dx = std::clamp(dx + stick_x * kSpeed * seconds, -touch::kSkillAimX / 2, touch::kSkillAimX / 2);
        dy = std::clamp(dy + stick_y * kSpeed * seconds, -touch::kSkillAimUp / 2, touch::kSkillAimDown / 2);
    }
    return Placing::Held;
}

} // namespace d2d::client
