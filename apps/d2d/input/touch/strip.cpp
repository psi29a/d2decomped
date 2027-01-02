// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/strip.hpp"

#include <cmath>
#include <cstdint>

namespace d2d::client::touch {

void StripDrag::begin(float x, float y, float top, float foot, float right, float scroll, std::uint32_t now_ms) {
    state_ = State::Pressed;
    start_x_ = x;
    start_y_ = y;
    top_ = top;
    foot_ = foot;
    right_ = right;
    from_ = scroll_ = scroll;
    started_ = now_ms;
}

auto StripDrag::move(float x, float y, std::uint32_t now_ms) -> State {
    const float along = x - start_x_, off = std::abs(y - start_y_);
    if (state_ == State::Pressed) {
        if (std::hypot(along, off) > kStart) state_ = off > std::abs(along) ? State::Carries : State::Scrolls;
        else if (now_ms - started_ >= kLiftMs) state_ = State::Carries;
    }
    if (state_ == State::Scrolls && (y < top_ - kLeave || y > foot_ + kLeave || x > right_)) {   // out of the row: it wasn't a scroll
        state_ = State::Carries;
        scroll_ = from_;
    }
    if (state_ == State::Scrolls) scroll_ = from_ - along;
    return state_;
}

}  // namespace d2d::client::touch
