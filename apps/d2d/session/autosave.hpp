// SPDX-License-Identifier: GPL-3.0-or-later
// When the game saves by itself (docs/research/re/net-join.md "The autosave").
#pragma once

#include <cstdint>

namespace d2d::client {

inline constexpr std::uint32_t kAutosaveFrames = 0x2000;   // 327.68 s of the game's clock

// Whether the game's frame went past a multiple of 0x2000 between `before` and `after` (a tick may run several).
[[nodiscard]] constexpr bool autosave_due(std::uint32_t before, std::uint32_t after) {
    return before / kAutosaveFrames != after / kAutosaveFrames;
}

}  // namespace d2d::client
