// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/loot_wheel.hpp"

#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <numbers>

namespace d2d::client::touch {
namespace {
constexpr float kReach = 128.f, kPlace = 64.f, kMiddle = 40.f;   // how far out the drops are, their squares, Take all's radius
constexpr float kStep = 31.5f, kWideStep = 40.f;             // degrees from one to the next: eight of them, or fewer
constexpr float kBelow = 48.f;                               // how far under the middle the lowest square's middle is
}  // namespace

void LootWheel::open(const Box& button, std::size_t count, std::int64_t finger) {
    *this = {};
    count_ = count;
    finger_ = finger;
    opening_ = true;
    const float side = (kReach + kPlace * .5f) * unit();
    const auto within = [](float value, float least, float most) { return std::max(least, std::min(value, most)); };
    centre_x_ = std::round(within(button.centre_x(), safe_inset.left + side, viewport_width - safe_inset.right - side));
    centre_y_ = std::round(within(button.centre_y(), safe_inset.top + side, viewport_height - safe_inset.bottom - (kBelow + kPlace * .5f) * unit()));
}

int LootWheel::places() const {
    if (count_ <= std::size_t(kPlaces)) return int(count_);
    return int(std::min(count_ - index(0), std::size_t(kPlaces - 1))) + 1;
}

std::size_t LootWheel::more() const { return count_ > std::size_t(kPlaces) ? count_ - std::size_t(places() - 1) : 0; }

Box LootWheel::place(int order) const {
    const int many = places();
    const float step = many > 6 ? kStep : kWideStep, angle = (90.f + (float(many - 1) * .5f - float(order)) * step) * std::numbers::pi_v<float> / 180.f;
    const float side = std::round(kPlace * unit());
    return { std::round(centre_x_ + std::cos(angle) * kReach * unit() - side * .5f), std::round(centre_y_ - std::sin(angle) * kReach * unit() - side * .5f), side, side };
}

Box LootWheel::centre() const { return round_box(centre_x_, centre_y_, kMiddle * unit()); }

Box LootWheel::whole() const { return round_box(centre_x_, centre_y_, (kReach + kPlace * .5f + 12.f) * unit()); }

LootPick LootWheel::event(std::int64_t finger, Phase phase, float x, float y, const std::function<bool(std::size_t)>& there) {
    if (phase == Phase::Down && finger_ == -1) { finger_ = finger; opening_ = false; }
    if (finger != finger_) return {};
    if (phase == Phase::Cancel) { finger_ = -1; opening_ = on_centre_ = false; lit_ = -1; return {}; }
    // The place whose way the thumb is, from the middle's rim to a little past the squares.
    const float away = std::hypot(x - centre_x_, y - centre_y_) / unit();
    on_centre_ = away <= kMiddle + 4.f;
    lit_ = -1;
    if (!on_centre_ && away <= kReach + kPlace) {
        float nearest = kPlace * .75f * unit();
        for (int at = 0; at < places(); ++at) {
            const auto box = place(at);
            // Along the same way at any distance: a short slide does.
            const float out_x = centre_x_ + (x - centre_x_) / away / unit() * kReach * unit(), out_y = centre_y_ + (y - centre_y_) / away / unit() * kReach * unit();
            const float apart = std::hypot(box.centre_x() - out_x, box.centre_y() - out_y);
            if (apart < nearest && (turns(at) || there(index(at)))) { nearest = apart; lit_ = at; }
        }
    }
    if (phase != Phase::Up) return {};
    const int chosen = lit_;
    const bool all = on_centre_ && !opening_;
    finger_ = -1;
    opening_ = on_centre_ = false;
    lit_ = -1;
    if (all) return { one_by_one_ ? LootPick::Kind::Next : LootPick::Kind::All, 0 };
    if (chosen < 0) return {};
    if (turns(chosen)) { page_ = index(0) + std::size_t(kPlaces - 1) >= count_ ? 0 : page_ + 1; return {}; }
    return { LootPick::Kind::Take, index(chosen) };
}

}  // namespace d2d::client::touch
