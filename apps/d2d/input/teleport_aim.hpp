// SPDX-License-Identifier: GPL-3.0-or-later
// Shared display and release validation for predicted Teleport destinations, and a pad's hold that places a ground spell.
#pragma once

#include "input/touch/input.hpp"

#include <cstdint>
#include <utility>

namespace d2d::client {

std::pair<float, float> teleport_stick_drag(float x, float y, float magnitude);

// A ground spell's press: too short to tell yet, being placed, let go as a tap (it aims itself), let go placed.
enum class Placing { Waiting, Held, Tapped, Cast };

struct TeleportAim {
    static constexpr std::uint32_t kTapMs = 220;
    int button = -1, item = -1;
    touch::Target preview{}, displayed{};
    float dx = 0, dy = 0;
    bool manual = false, shown = false;
    bool ground = false;                      // a ground spell: `dx`, `dy` is where the stick has moved the spot to
    std::uint32_t pressed_ms = 0, moved_ms = 0;

    void clear() { *this = {}; }
    void display() { displayed = preview; shown = true; }
    bool matches(const touch::Target& current) const;
    // One frame of a ground spell's hold; the stick moves the spot, which stays when it springs back.
    Placing place(bool down, std::uint32_t now_ms, float stick_x, float stick_y);
    [[nodiscard]] bool placing(std::uint32_t now_ms) const { return button >= 0 && (!ground || now_ms - pressed_ms >= kTapMs); }
};

} // namespace d2d::client
