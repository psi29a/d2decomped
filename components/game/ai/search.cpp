// SPDX-License-Identifier: GPL-3.0-or-later
// A good unit's second-target search (FUN_005ddc30): the merc's and Flavie's.
#include "ai.hpp"

#include "ai/units.hpp"
#include "gamedata.hpp"
#include "level.hpp"

#include <monsters.hpp>

#include <cmath>
#include <cstddef>
#include <span>
#include <vector>

namespace d2d::game {

// FUN_005ddc30 with no skill-set target (FUN_005dd610: FUN_005730e0 finds
// none on a merc or an NPC) -> rules::search_sight / sight_choice: the
// near rooms' monsters (FUN_005dce60: the searcher's room's near list,
// each room's units newest first via rules::room_order / UnitState::room_stamp),
// not good, mode-live and attackable (FUN_005dc970 -> FUN_005541b0: !gone &&
// mode != DT && mode != DD; FUN_00451f30 flag 0x04), out of town, their
// MonStats threat; sight from them to it; FUN_005dd510's path test a type
// 2 (toward) path to the primary. Their state 0x92 (invis) skip needs no
// test: only Baal into the stairs (FUN_005ef620: gone, so not live) and
// the Ancients' statues (FUN_0063efa0 case 0x219: objects here) take it.
int second_target(const GameData& game_data, const Level& level, const Crowd& crowd, const UnitState& unit, int size, std::span<const Monster> monsters,
                  bool town, int& gap) {
    const auto sub = [](float cells) { return int(std::floor(cells * 5)); };
    const auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
    const int at_x = sub(unit.x), at_y = sub(unit.y);
    std::vector<int> rooms;
    for (const auto& [room_level, room] : near_rooms(game_data, level, unit.x, unit.y))
        if (room_level == &level) rooms.push_back(room);
    std::vector<d2d::rules::RoomUnit> listed;
    listed.reserve(monsters.size());
    for (const auto& monster : monsters)
        listed.push_back({ room_of(level, monster.unit.x, monster.unit.y),
                           monster.type >= 0 && std::size_t(monster.type) < game_data.monsters.types.size(),
                           monster.unit.room_stamp });
    std::vector<d2d::rules::SightFoe> sight_foes;
    std::vector<int> sight_index;
    const auto wall = [&](int wall_x, int wall_y) { return level.blocked(centre(wall_x), centre(wall_y), 0x04); };
    for (const int index : d2d::rules::room_order(listed, rooms)) {
        const auto& monster = monsters[std::size_t(index)];
        const auto& foe_type = game_data.monsters.types[std::size_t(monster.type)];
        const int foe_x = sub(monster.unit.x), foe_y = sub(monster.unit.y);
        const bool live_attackable = !monster.gone && monster.mode != "DT" && monster.mode != "DD"
                                  && monster.killable && !monster.buried && !monster.aloft && !monster.riding && !monster.rising;
        auto& entry = sight_foes.emplace_back(d2d::rules::SightFoe{ d2d::rules::near_distance(foe_x - at_x, foe_y - at_y, foe_type.size), foe_type.threat,
                                                                    live_attackable && !town && !d2d::rules::friends(2, monster.align) });
        entry.blocked = entry.enemy && entry.distance < 0x31 && d2d::rules::sight_blocked(foe_x, foe_y, foe_type.size, at_x, at_y, size, wall);
        sight_index.push_back(index);
    }
    gap = 0x7fffffff;
    const auto path_to_primary = [&](int pick) {
        const auto& foe = monsters[std::size_t(sight_index[std::size_t(pick)])];
        return d2d::rules::path_found(at_x, at_y, sub(foe.unit.x), sub(foe.unit.y), 5, [&](int step_x, int step_y) {
            return level.unit_blocked(centre(step_x), centre(step_y), unit.shape) || crowd.at(centre(step_x), centre(step_y), &unit);
        });
    };
    const int chosen = d2d::rules::sight_choice(sight_foes, d2d::rules::search_sight(sight_foes), path_to_primary, gap);
    return chosen >= 0 ? sight_index[std::size_t(chosen)] : -1;
}

}  // namespace d2d::game
