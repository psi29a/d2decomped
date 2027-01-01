// SPDX-License-Identifier: GPL-3.0-or-later
// When the game saves by itself (docs/research/re/net-join.md "The autosave"), and d2d's own: a save that failed tried again.
#pragma once

#include <cstdint>

namespace d2d::client {

inline constexpr std::uint32_t kAutosaveFrames = 0x2000;   // 327.68 s of the game's clock

// Whether the game's frame went past a multiple of 0x2000 between `before` and `after` (a tick may run several).
[[nodiscard]] constexpr bool autosave_due(std::uint32_t before, std::uint32_t after) {
    return before / kAutosaveFrames != after / kAutosaveFrames;
}

inline constexpr std::uint32_t kSaveRetryMs = 5000;

// A save owed after a trade: due at once, then every kSaveRetryMs till one is written.
struct OwedSave {
    bool owed = false, tried = false;
    std::uint32_t tried_ms = 0;
    // A new one: due now, whatever the last try was.
    constexpr void owe() { *this = { .owed = true }; }
    [[nodiscard]] constexpr bool due(std::uint32_t now_ms) const { return owed && (!tried || now_ms - tried_ms >= kSaveRetryMs); }
    // A try at `now_ms`: one that wasn't written stays owed.
    constexpr void attempted(bool written, std::uint32_t now_ms) { *this = { .owed = !written, .tried = true, .tried_ms = now_ms }; }
};

}  // namespace d2d::client
