// SPDX-License-Identifier: GPL-3.0-or-later
// What a new game takes from the character's save: its map seed and its act.
#pragma once

#include "d2s.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace d2d::d2s {

// The save's difficulty bytes in a game on `difficulty`: that one's act (its low 7 bits, 5 or more act 1, FUN_0056a090)
// with 0x80, the others 0, as FUN_00568f20 saves them. So the act is kept on the difficulty last played only.
[[nodiscard]] inline std::array<std::uint8_t, 3> played_on(const std::array<std::uint8_t, 3>& bytes, int difficulty) {
    const auto index = std::size_t(std::clamp(difficulty, 0, 2));
    const int act = bytes[index] & 0x7f;
    std::array<std::uint8_t, 3> played{};
    played[index] = std::uint8_t(0x80 | (act < 5 ? act : 0));
    return played;
}

// A game about to start: its difficulty, whether it's single player's (not one others join), the seed forced on it
// (--seed) and the seed of a new map.
struct NewGame {
    int difficulty = 0;
    bool single_player = true;
    std::optional<std::uint32_t> forced;
    std::uint32_t fresh = 0;
};

// FUN_0056a090: the save's own map (+0xab), kept only in a single player game (type 3; a TCP/IP host's is 2,
// FUN_00477ca0) on the difficulty the save was last played on (that difficulty's byte, +0xa8 on, has 0x80), else the
// new one (FUN_0052c280). A map id of 0 is none here: d2d's early saves hold 0 (deviations.md improvement 2).
[[nodiscard]] inline bool keeps_map(const Header& save, const NewGame& game) {
    const auto played = save.difficulty[std::size_t(std::clamp(game.difficulty, 0, 2))];
    return !game.forced && game.single_player && (played & 0x80) != 0 && save.map_id != 0;
}
[[nodiscard]] inline std::uint32_t game_map_seed(const Header& save, const NewGame& game) {
    return keeps_map(save, game) ? save.map_id : game.forced.value_or(game.fresh);
}

// The maps of one run's games: --seed's for all of them, else a new one drawn for each game that doesn't keep its save's
// (FUN_0052c280 makes one for every game, 31 bits). The next new map is known ahead, so a game's world can be laid
// out before it starts.
class MapSeeds {
public:
    using Draw = std::uint32_t (*)();
    MapSeeds(std::optional<std::uint32_t> forced, Draw draw) : forced_(forced), draw_(draw), next_(draw() & kMask) {}

    // The map a game would have if it started now.
    [[nodiscard]] std::uint32_t would_be(const Header& save, int difficulty, bool single_player) const {
        return game_map_seed(save, game(difficulty, single_player));
    }
    // The map of a game starting now.
    [[nodiscard]] std::uint32_t start(const Header& save, int difficulty, bool single_player) {
        const auto starting = game(difficulty, single_player);
        if (!forced_ && !keeps_map(save, starting)) next_ = draw_() & kMask;
        return game_map_seed(save, starting);
    }
    // A starting game's own seed, new each time whether or not it keeps its save's map; none when one is forced (the
    // game's is the map's then).
    [[nodiscard]] std::optional<std::uint32_t> game_seed() const {
        if (forced_) return std::nullopt;
        return draw_() & kMask;
    }

private:
    static constexpr std::uint32_t kMask = 0x7fffffff;   // FUN_00650de0's
    [[nodiscard]] NewGame game(int difficulty, bool single_player) const {
        return { .difficulty = difficulty, .single_player = single_player, .forced = forced_, .fresh = next_ };
    }
    std::optional<std::uint32_t> forced_;
    Draw draw_;
    std::uint32_t next_;
};

}  // namespace d2d::d2s
