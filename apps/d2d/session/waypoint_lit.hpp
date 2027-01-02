// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's own: a waypoint the character already has is drawn lit (deviations.md #40). The picture's alone: the
// game's object keeps its mode; World::lit_waypoints is the host's half, a first click opening the panel.
#pragma once

#include <array>
#include <cstdint>
#include <span>
#include <vector>

namespace d2d::d2s {
struct Header;
}
namespace d2d::game {
struct GameData;
struct Level;
struct UnitState;
}

namespace d2d::client {

inline bool g_lit_waypoints = false;     // --toggle lit_waypoints=on

// The waypoints the screen's player had as they came onto the level: one first touched there lights up as ever.
struct KnownWaypoints {
    const d2d::game::Level* level = nullptr;
    int player = -1;
    std::array<std::uint8_t, 5> bits{};           // Header::waypoints, this difficulty's

    // Each frame: takes `header`'s on another level or for another player.
    void see(const d2d::game::Level& shown, int player_id, const d2d::d2s::Header& header);
    // Toggle on: those they had go to ON in `drawn`, made here as a copy of `states` when it's empty.
    // `states`: the View's, the level's and then its neighbours'.
    void light(const d2d::game::GameData& game_data, std::span<const d2d::game::UnitState> states, std::vector<d2d::game::UnitState>& drawn) const;
};

}  // namespace d2d::client
