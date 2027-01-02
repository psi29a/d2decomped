// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace d2d::client::touch {
namespace {
constexpr int kLearned = 10, kFightsToUndo = 2, kMissesToAsk = 5;
constexpr std::uint32_t kMarkMs = 40;
constexpr std::size_t kLongestWay = 64;
}

void SkillDrag::begin(float x, float y, float attack_x, float attack_y, bool can_flick, std::uint32_t now) {
    *this = {};
    start_x_ = origin_x_ = x;
    start_y_ = origin_y_ = y;
    const float away = std::hypot(attack_x - x, attack_y - y);
    can_flick_ = can_flick && away > 1.f;
    if (can_flick_) { toward_x_ = (attack_x - x) / away; toward_y_ = (attack_y - y) / away; }
    started_ = now;
    before_ = lately_ = seen_ = { x, y, now };
}

bool SkillDrag::move(float x, float y, std::uint32_t now) {
    if (now == seen_.when && x == seen_.x && y == seen_.y) return false;   // told twice
    seen_ = { x, y, now };
    const float across = x - start_x_, down = y - start_y_, length = std::hypot(across, down);
    const bool quick = std::hypot(x - before_.x, y - before_.y) >= kFlickSpeed * float(now - before_.when);
    if (now - lately_.when >= kMarkMs) { before_ = lately_; lately_ = { x, y, now }; }
    if (!flicked_ && can_flick_ && quick && now - started_ <= kFlickMs && length >= kFlickLength && across * toward_x_ + down * toward_y_ >= kFlickCone * length) {
        flicked_ = left_ = true;
        dragged_ = returned_ = false;
        flicked_at_ = now;
        origin_x_ = x;
        origin_y_ = y;
        return true;
    }
    if (flicked_ && !dragged_ && now - flicked_at_ <= kFlickSettleMs) { origin_x_ = x; origin_y_ = y; }
    else if (std::hypot(x - origin_x_, y - origin_y_) > kAimSlop) dragged_ = true;
    left_ = left_ || length > kFlickLength;
    returned_ = left_ && length <= kReturned;
    return false;
}

bool SkillDrag::lift(float x, float y, std::uint32_t now) {
    const bool flick = move(x, y, now);
    if (!flicked_ && !left_ && now - started_ <= kFlickMs && std::hypot(x - start_x_, y - start_y_) < kTapLength) dragged_ = false;
    return flick;
}

void SkillDrag::aim_from(float x, float y) {
    start_x_ = origin_x_ = x;
    start_y_ = origin_y_ = y;
    can_flick_ = left_ = returned_ = points_ = false;
}

bool SkillDrag::swipes(float x, float y) const {
    // `edge` and `bend`: of how far out the thumb rested, of the swipe's length. One that is a swipe stays it a little longer, so the aim doesn't flicker.
    const float edge = swiping_ ? .2f : .3f, bend = swiping_ ? .2f : .1f;
    const float across = x - rest_.x, down = y - rest_.y, length = std::hypot(across, down);
    const float before = std::hypot(rest_.x - middle_.x, rest_.y - middle_.y), out = std::hypot(x - middle_.x, y - middle_.y);
    if (length <= kStroke || before <= 3.f * kMillimetre || std::abs(out - before) <= edge * before || way_.size() > kLongestWay) return false;
    return std::ranges::all_of(way_, [&](const Spot& spot) { return std::abs((spot.x - rest_.x) * down - (spot.y - rest_.y) * across) < bend * length * length; });
}

void SkillDrag::point(float x, float y, std::uint32_t now) {
    if (!dragged_ || !points_) {
        middle_ = rest_ = { origin_x_, origin_y_ };
        still_ = { x, y };
        still_at_ = now;
        way_.clear();
        swiping_ = false;
        points_ = dragged_;
        if (!dragged_) return;
    }
    if (std::hypot(x - still_.x, y - still_.y) > kMillimetre) {
        if (now - still_at_ >= kRestMs) {                    // it rested there: a swipe's way is the aim from now on, and the next one starts here
            const float across = still_.x - rest_.x, down = still_.y - rest_.y, length = std::hypot(across, down);
            if (swipes(still_.x, still_.y)) {
                const float behind = std::clamp(length, 6.f * kMillimetre, kLeash);
                middle_ = { still_.x - across / length * behind, still_.y - down / length * behind };
            }
            rest_ = still_;
            way_.clear();
            swiping_ = false;
        } else if (way_.size() <= kLongestWay) way_.push_back(still_);
        still_ = { x, y };
        still_at_ = now;
    }
    const float across = x - middle_.x, down = y - middle_.y, length = std::hypot(across, down);
    if (length > kLeash) middle_ = { x - across / length * kLeash, y - down / length * kLeash };
    swiping_ = swipes(x, y);
    const auto& from = swiping_ ? rest_ : middle_;
    origin_x_ = from.x;
    origin_y_ = from.y;
}

FlickLesson::Ask FlickLesson::ask(bool calm) const {
    if (!calm) return Ask::None;
    if (way == SecondSkills::Both && refused < 2 && good >= kLearned * (refused + 1)) return Ask::RemoveButton;
    if (way == SecondSkills::Flick && !offered_back && missed >= kMissesToAsk) return Ask::BringBack;
    return Ask::None;
}

void FlickLesson::answer(Ask asked, bool yes) {
    if (asked == Ask::RemoveButton) {
        if (!yes) { ++refused; return; }
        way = SecondSkills::Flick;
        undo_fights = kFightsToUndo;
        missed = 0;
    } else if (asked == Ask::BringBack) {
        offered_back = true;
        if (yes) undo();
    }
}

} // namespace d2d::client::touch
