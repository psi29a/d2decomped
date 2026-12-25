// SPDX-License-Identifier: GPL-3.0-or-later
// With the run toggle on, how far the stick is tilted walks or runs. d2d's own: game.exe has no pad.
#pragma once

#include <cstdint>
#include <optional>

namespace d2d::client::pad {

inline constexpr float kRunTilt = .7f;                  // past the dead zone, 0..1: from here a walk becomes a run
inline constexpr float kWalkTilt = .55f;                // and below here a run becomes a walk
inline constexpr std::uint32_t kEaseMs = 80;            // held there this long, so letting the stick go isn't a walk

struct StickGait {
    bool eased = false;                                 // the toggle is on, but the tilt walks
    bool moving = false;                                // the stick was tilted last frame
    std::uint32_t low_since = 0;                        // 0: not below kWalkTilt

    /** What to set the hero's running to now, or nothing to leave it. `running`: as the hero is. */
    [[nodiscard]] std::optional<bool> step(bool running, bool active, float tilt, std::uint32_t now_ms);
    /** The toggle's press: the running to set, or nothing when the hero walks already. */
    [[nodiscard]] std::optional<bool> toggle(bool running);
    /** The held Run key is up: the hero walks, and no tilt brings the run back. */
    void run_ended() { eased = false; low_since = 0; }
};

inline std::optional<bool> StickGait::step(bool running, bool active, float tilt, std::uint32_t now_ms) {
    const bool started = active && !moving;
    moving = active;
    if (eased) {
        if (active && tilt < kRunTilt) return std::nullopt;
        eased = false;
        low_since = 0;
        return true;
    }
    if (!active || !running || tilt >= (started ? kRunTilt : kWalkTilt)) { low_since = 0; return std::nullopt; }
    if (low_since == 0) low_since = now_ms == 0 ? 1 : now_ms;
    if (!started && now_ms - low_since < kEaseMs) return std::nullopt;
    eased = true;
    return false;
}

inline std::optional<bool> StickGait::toggle(bool running) {
    low_since = 0;
    if (eased) { eased = false; return std::nullopt; }
    return !running;
}

}  // namespace d2d::client::pad
