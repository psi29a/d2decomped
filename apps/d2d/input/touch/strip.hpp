// SPDX-License-Identifier: GPL-3.0-or-later
// A row of pictures that slides sideways under a finger, and gives one up to a finger that leaves it. No SDL or game rules.
#pragma once

#include <cstdint>

namespace d2d::client::touch {

/**
 * One finger on the row: along it scrolls, up or down off it takes the picture first touched along, and so does a rest.
 * A scroll that then leaves the row takes it too: the way to a far button is nearly level at first, and to the lowest ones all along.
 */
class StripDrag {
public:
    enum class State : std::uint8_t { None, Pressed, Scrolls, Carries };
    static constexpr float kStart = 12.f;                    // logical units: a tap may slip as far
    static constexpr float kLeave = 30.f;                    // past the edge before a scroll gives way: a thumb's sweep bows
    static constexpr std::uint32_t kLiftMs = 350;

    /** `top`, `foot` and `right`: the row's edges, the buttons past the last; `scroll`: how far it's along now. */
    void begin(float x, float y, float top, float foot, float right, float scroll, std::uint32_t now_ms);
    State move(float x, float y, std::uint32_t now_ms);
    void clear() { *this = {}; }

    [[nodiscard]] State state() const { return state_; }
    [[nodiscard]] float scroll() const { return scroll_; }   // where the finger has it, not yet held to its ends

private:
    State state_ = State::None;
    float start_x_ = 0, start_y_ = 0, top_ = 0, foot_ = 0, right_ = 0, from_ = 0, scroll_ = 0;
    std::uint32_t started_ = 0;
};

}  // namespace d2d::client::touch
