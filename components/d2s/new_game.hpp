// SPDX-License-Identifier: GPL-3.0-or-later
// What a new game takes from the character's save: its map seed.
#pragma once

#include "d2s.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace d2d::d2s {

// A game about to start: its difficulty, the seed forced on it (--seed) and the seed of a new map.
struct NewGame {
    int difficulty = 0;
    std::optional<std::uint32_t> forced;
    std::uint32_t fresh = 0;
};

// FUN_0056a090: the save's own map (+0xab), kept only when the save was last played on this game's difficulty (that
// difficulty's byte, +0xa8 on, has 0x80), else the new one (FUN_0052c280). A map id of 0 is none here: d2d's early
// saves hold 0 (deviations.md improvement 2).
[[nodiscard]] inline std::uint32_t game_map_seed(const Header& save, const NewGame& game) {
    if (game.forced) return *game.forced;
    const auto played = save.difficulty[std::size_t(std::clamp(game.difficulty, 0, 2))];
    return (played & 0x80) != 0 && save.map_id != 0 ? save.map_id : game.fresh;
}

}  // namespace d2d::d2s
