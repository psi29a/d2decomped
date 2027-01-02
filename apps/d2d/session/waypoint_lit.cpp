// SPDX-License-Identifier: GPL-3.0-or-later
#include "session/waypoint_lit.hpp"

#include <ai/units.hpp>
#include <d2s.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <world.hpp>

#include <cstddef>
#include <span>
#include <string_view>
#include <vector>

namespace d2d::client {

// game.exe lights a waypoint for the game, not for the character: FUN_00547210 makes one outside a town in mode 0
// whatever bits the players have; a touch (FUN_00584e30) or an arrival queued by FUN_00547170 sets mode 1.
void KnownWaypoints::see(const d2d::game::Level& shown, int player_id, const d2d::d2s::Header& header) {
    if (level == &shown && player == player_id) return;
    level = &shown;
    player = player_id;
    bits = header.waypoints[std::size_t(header.active_difficulty())];
}

// Mode 1 (OP), a click's or an arrival's lighting up, is covered too: one shown lit doesn't go out to light again.
void KnownWaypoints::light(const d2d::game::GameData& game_data, std::span<const d2d::game::UnitState> states, std::vector<d2d::game::UnitState>& drawn) const {
    if (!g_lit_waypoints || level == nullptr) return;
    std::size_t first = 0;                        // the level's first state among `states`
    const auto light_level = [&](const d2d::game::Level& one) {
        const int index = d2d::game::waypoint_index(game_data, one.id);
        const bool had = index >= 0 && std::size_t(index) < bits.size() * 8 && (bits[std::size_t(index) / 8] >> (index % 8) & 1) != 0;
        for (std::size_t i = 0; had && i < one.npcs.size() && first + i < states.size(); ++i) {
            const auto& npc = one.npcs[i];
            const auto& state = states[first + i];
            if (npc.root != "objects" || npc.operate_fn != d2d::rules::operate_fn::kWaypoint
                || (state.mode.empty() ? std::string_view(npc.mode) : state.mode) == "ON") continue;
            if (drawn.empty()) drawn.assign(states.begin(), states.end());
            drawn[first + i].mode = "ON";
        }
        first += one.npcs.size();
    };
    light_level(*level);
    for (const auto& neighbour : level->nearby) light_level(*neighbour.level);
}

}  // namespace d2d::client
