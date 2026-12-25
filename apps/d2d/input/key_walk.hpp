// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's WASD walk (deviations.md improvement 25, the "wasd_move" toggle, off
// by default): W, A, S and D held walk the screen's player as the left stick
// does (ClientSession::pad_walk). game.exe walks only by the mouse. No SDL in
// here: the session reads the keys and hands them in.
#pragma once

#include <cstdint>

namespace d2d::client::key_walk {

// The four keys, as the key config's Windows virtual keys (keyconfig.hpp).
inline constexpr std::uint16_t kUp = 'W', kLeft = 'A', kDown = 'S', kRight = 'D';

// Which of the four are held this frame.
struct Held { bool upward = false, left = false, downward = false, right = false; };

// A screen direction (x right, y down), unit length, as the stick's PadMove.
struct Step { float x = 0, y = 0; bool active = false; };

// Whether `key` is a walk key while the toggle is `enabled`: then it fires
// none of the key config's functions or click keys.
[[nodiscard]] constexpr bool takes(bool enabled, std::uint16_t key) {
    return enabled && (key == kUp || key == kLeft || key == kDown || key == kRight);
}

// The walk for `held`: one key straight, two neighbours a diagonal, opposite
// keys cancel. None while the toggle is off or `can_walk` is false (a panel,
// a menu, chat or another text box has the keys).
[[nodiscard]] constexpr Step direction(bool enabled, bool can_walk, const Held& held) {
    if (!enabled || !can_walk) return {};
    const int across = int(held.right) - int(held.left), along = int(held.downward) - int(held.upward);
    if (across == 0 && along == 0) return {};
    constexpr float kDiagonal = 0.70710678f;   // 1 / sqrt(2): a diagonal stays unit length
    const float scale = across != 0 && along != 0 ? kDiagonal : 1.f;
    return { float(across) * scale, float(along) * scale, true };
}

}  // namespace d2d::client::key_walk
