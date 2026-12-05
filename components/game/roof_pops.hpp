// SPDX-License-Identifier: GPL-3.0-or-later
// The client's roof pops: a player standing in a preset's pop zone hides the
// roofs of its style there (Level::pop_presets; walls.md "Roofs pop").
#pragma once

#include <level.hpp>
#include <pops.hpp>

#include <cstddef>
#include <cstdint>
#include <span>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

class RoofPops {
public:
    using NearRoom = std::pair<const Level*, int>;
    // The controlled player at subtile (x, y) of `level`, in its room `room`
    // (Level::rooms index, -1 none) whose near list is `around`; `new_room`:
    // it came from another room. `now`: ms.
    void moved(const Level& level, int room, int x, int y, std::span<const NearRoom> around, bool new_room, std::uint32_t now);
    // Does a pop hide cell `cell`'s pick `index` of `level` at `now`?
    [[nodiscard]] bool hidden(const Level& level, std::uint32_t cell, std::size_t index, const Level::Pick& pick, std::uint32_t now) const;

private:
    struct Tile {
        bool popped = false;                            // its alpha 0: not drawn
        bool shown = false;                             // a kPopShown tile's flag 8 cleared
        bool hiding = false;                            // and set again at hide_at
        std::uint32_t hide_at = 0;
    };
    struct LevelState {
        std::uint32_t lays = 0;                         // Level::lays the tiles are from
        std::vector<std::vector<std::uint32_t>> timers;   // by preset, by zone
        std::unordered_map<std::uint64_t, Tile> tiles;  // cell << 16 | pick
    };
    LevelState& state(const Level& level);
    void apply(const Level& level, int room, const d2d::drlg::PopZone& zone, bool show, std::uint32_t ends, std::uint32_t now);
    std::unordered_map<const Level*, LevelState> levels_;
};

}  // namespace d2d::game
