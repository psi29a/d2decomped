// SPDX-License-Identifier: GPL-3.0-or-later
// Levels.txt and what stands on a level: shrines, object groups, waypoints.
#pragma once

#include <montypes.hpp>
#include <shrines.hpp>

#include <array>
#include <cstdint>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>

namespace d2d::game {

struct LevelTables {
    // LvlPrest Outdoors by Def: game.exe flags those presets' rooms 0x80000
    // (FUN_00667ed0), where monsters need no line of sight (FUN_0066ba70).
    std::vector<bool> prest_outdoors;
    // The levels a whole-level preset with LvlPrest AutoMap (row +0x30) makes:
    // FUN_00668100 brings their every room into the automap as they come up.
    std::set<int> prest_automap;
    std::vector<d2d::rules::ShrineRow> shrines;        // Shrines.txt
    std::vector<std::array<int, 2>> level_quest;       // Levels.txt QuestFlag, QuestFlagEx, by Id: the quest another's town portal there asks for
    std::vector<std::array<int, 4>> area_level;        // Levels.txt MonLvl1Ex..3Ex, then classic MonLvl1, by Id
    std::vector<d2d::rules::LevelMon> level_mon;       // Levels.txt monster columns, by Id
    std::vector<d2d::rules::ObjGroup> obj_groups;      // objgroup.txt rows by Offset (FUN_00552610)
    std::vector<std::uint8_t> obj_subclass;            // objects.txt SubClass by Id (+0x167: 552610's throttle, 0x40 a waypoint)
    std::vector<std::uint8_t> field;                   // expfield.d2: 256 x 256 directions (0-7, 8 the centre) toward (128, 128)
    // Waypoints (docs/research/re/waypoint.md): Levels.txt rows with a
    // Waypoint index, per act in index order; art ui\menu\waygate*.
    struct WaypointLevel { int waypoint = 0, level = 0; std::string name; };
    std::array<std::vector<WaypointLevel>, 5> waypoint_levels;
    std::unordered_map<int, std::string> level_names;  // Levels.txt Id -> LevelName (a string key)
    std::unordered_map<int, std::string> level_titles; // Levels.txt Id -> its LevelName's text (row +0x16e): a portal there shows it
    std::array<std::string, 2> den_titles;             // the Den of Evil's own name instead, [0] its quest closed, [1] open (rules::level_title_string)
    std::unordered_map<int, std::string> level_warp_names;   // Levels.txt Id -> LevelWarp (a string key): the name a warp there shows (row +0x1be)
};

}  // namespace d2d::game
