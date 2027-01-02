// SPDX-License-Identifier: GPL-3.0-or-later
// Loading what the outdoor generator needs from the game's tables and
// DS1s, through a `read(path) -> optional<vector<byte>>` callable (the app
// and the tests hand it their MPQ stack).
#pragma once

#include "drlg.hpp"
#include "outdoor.hpp"
#include "room_tiles.hpp"
#include "tile_pick.hpp"
#include "units.hpp"

#include <ds1.hpp>
#include <rules.hpp>
#include <txt.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::drlg {

int to_int(std::string_view text, int fallback = 0);

// MonPreset.txt's rows by act as {kind, id} (0 MonPlace, 1 MonStats,
// 2 SuperUniques), and the MonStats and SuperUniques row counts.
void load_unit_ids(UnitIds& ids, const d2d::txt::Table& preset, const d2d::txt::Table& monstats,
                   const d2d::txt::Table& superuniques, const d2d::txt::Table& monplace);

// The tables plus every DS1 the act 1 wilderness can place or stamp.
// Presets point into `maps`, so fill one in place and don't copy it.
struct OutdoorAssets {
    d2d::txt::Table levels, lvl_types, lvl_warp, lvl_maze;
    std::deque<Dt1File> dt1s;                           // loaded by load_room_dt1s, each level's own copies
    std::map<std::string, const Dt1File*> dt1_by_path;  // each file's first in `dt1s`, so it's unpacked once
    std::deque<d2d::ds1::Map> maps;
    OutdoorData data;
    OutdoorAssets() = default;
    OutdoorAssets(const OutdoorAssets&) = delete;
    OutdoorAssets& operator=(const OutdoorAssets&) = delete;
};

template <class Read> void load_outdoor_assets(OutdoorAssets& assets, Read&& read) {
    auto table = [&](const char* name) {
        const auto bytes = read(std::string(R"(data\global\excel\)") + name);
        return bytes ? d2d::txt::Table(*bytes, false, name) : d2d::txt::Table{};
    };
    // A LvlPrest / LvlTypes file name as FUN_0061e4a0 fixes it: '/' to '\', after DATA\GLOBAL\TILES.
    auto ds1 = [&](std::string_view rel) -> const d2d::ds1::Map* {
        if (rel.empty() || rel == "0") return nullptr;
        std::string path = R"(data\global\tiles\)";
        for (const char letter : rel) path.push_back(letter == '/' ? '\\' : letter);
        const auto bytes = read(path);
        if (!bytes) return nullptr;
        try { return &assets.maps.emplace_back(*bytes); } catch (...) { return nullptr; }
    };
    assets.levels = table("Levels.txt");
    assets.lvl_types = table("LvlTypes.txt");
    assets.lvl_warp = table("LvlWarp.txt");
    assets.lvl_maze = table("LvlMaze.txt");
    // Unit ids (FUN_00665950): MonPreset by act, as game.exe compiles it.
    load_unit_ids(assets.data.ids, table("MonPreset.txt"), table("MonStats.txt"), table("SuperUniques.txt"), table("MonPlace.txt"));
    const auto prest = table("LvlPrest.txt");
    for (std::size_t row = 0; row < prest.size(); ++row) {
        const int def = to_int(prest.get(row, "Def"));
        const auto name = prest.get(row, std::optional<std::size_t>{ 0 });
        if (def < 1 || !name.starts_with("Act ")) continue;   // the acts' presets (not the Expansion header row)
        Preset preset{ to_int(prest.get(row, "SizeX")), to_int(prest.get(row, "SizeY")), to_int(prest.get(row, "Files")),
                  to_int(prest.get(row, "Scan")), to_int(prest.get(row, "Pops")),
                  to_int(prest.get(row, "LevelId")), to_int(prest.get(row, "KillEdge")), std::uint32_t(std::stoul("0" + std::string(prest.get(row, "Dt1Mask")))), {} };
        for (int i = 0; i < 6; ++i) preset.maps[std::size_t(i)] = ds1(prest.get(row, "File" + std::to_string(i + 1)));
        preset.populate = to_int(prest.get(row, "Populate"));
        preset.logicals = to_int(prest.get(row, "Logicals"));
        preset.animate = to_int(prest.get(row, "Animate"));
        preset.fill_blanks = to_int(prest.get(row, "FillBlanks"));
        preset.pop_pad = to_int(prest.get(row, "PopPad"));
        assets.data.presets[def] = preset;
    }
    const auto sub = table("LvlSub.txt");
    for (std::size_t row = 0; row < sub.size(); ++row) {
        Sub sub_row;
        sub_row.type = to_int(sub.get(row, "Type"), -1);
        sub_row.check_all = to_int(sub.get(row, "CheckAll"));
        sub_row.bord_type = to_int(sub.get(row, "BordType"));
        sub_row.grid_size = std::max(1, to_int(sub.get(row, "GridSize"), 1));
        sub_row.dt1_mask = std::uint32_t(std::stoul("0" + std::string(sub.get(row, "Dt1Mask"))));
        for (int type = 0; type < 5; ++type) {
            sub_row.prob[std::size_t(type)] = to_int(sub.get(row, "Prob" + std::to_string(type)));
            sub_row.trials[std::size_t(type)] = to_int(sub.get(row, "Trials" + std::to_string(type)));
            sub_row.max[std::size_t(type)] = to_int(sub.get(row, "Max" + std::to_string(type)));
        }
        if (sub_row.type >= 0) sub_row.map = ds1(sub.get(row, "File"));
        assets.data.subs.push_back(sub_row);
    }
}

// The DT1s rooms of LvlTypes row `type` can list (by mask bit), plus the
// three every room gets (FUN_0066f240).
template <class Read> RoomDt1s load_room_dt1s(OutdoorAssets& assets, Read&& read, int type) {
    RoomDt1s dt1s;
    auto load = [&](const std::string& rel) -> const Dt1File* {
        if (rel.empty() || rel == "0") return nullptr;
        std::string path = R"(data\global\tiles\)", name;
        for (const char letter : rel) path.push_back(letter == '/' ? '\\' : letter);
        for (const char letter : rel.substr(rel.find_last_of("/\\") + 1)) name.push_back(char(std::tolower(static_cast<unsigned char>(letter))));
        if (const auto known = assets.dt1_by_path.find(path); known != assets.dt1_by_path.end()) return &assets.dt1s.emplace_back(*known->second);
        const auto bytes = read(path);
        if (!bytes) return nullptr;
        return assets.dt1_by_path[path] = &assets.dt1s.emplace_back(dt1_heads(std::move(name), *bytes));
    };
    // FUN_0061eaa0's row `type`: 1.14d's Ids are the compiled row numbers. Its names were fixed by FUN_0061e4a0.
    for (std::size_t row = 0; row < assets.lvl_types.size(); ++row)
        if (to_int(assets.lvl_types.get(row, "Id"), -1) == type)
            for (int i = 0; i < 32; ++i) dt1s.by_bit[std::size_t(i)] = load(std::string(assets.lvl_types.get(row, "File " + std::to_string(i + 1))));
    dt1s.always = { load("Act1/Outdoors/Blank.dt1"), load("Act1/Barracks/InvisWal.dt1"), load("Act1/Barracks/Warp.dt1") };
    return dt1s;
}

// Level `id`'s warp slots (Levels.txt Warp0..7) with their LvlWarp rows.
std::array<WarpSlot, 8> warp_slots(const OutdoorAssets& assets, int id);

// Levels.txt row by Id.
std::optional<std::size_t> level_row(const d2d::txt::Table& levels, int id);

// A level apart from the act layout: its OffsetX / Y, from its Depend
// level's when it has one (FUN_00642d10).
std::pair<int, int> level_origin(const d2d::txt::Table& levels, std::size_t row);

// A level's size in tiles on a difficulty (Levels.txt SizeX / SizeY and their (N), (H)).
std::pair<int, int> level_size(const d2d::txt::Table& levels, std::size_t row, int difficulty);

// Sizes on a difficulty and anchors for the act layout.
// Sizes and offsets kept to what a level can be (1.14d's largest is 400
// tiles), so the layout's sums stay far from overflowing.
LevelDefs level_defs(const d2d::txt::Table& levels, int difficulty);

// Act 1's layout from the map seed: the act seed is `{map seed, 666}`
// stepped once (FUN_00642da0).
d2d::rules::Rng act_seed(std::uint32_t map_seed);
std::vector<Placed> act1_from_map_seed(const LevelDefs& defs, std::uint32_t map_seed);

// Two rects that touch on one axis and overlap on the other
// (FUN_0066b880 with overlap -1).
bool edge_shared(const Placed& first, const Placed& second);

// A level's Vis0..7 / Warp0..7 as its level record holds them once the act
// is made (FUN_0066c040's): Levels.txt's, and each chain link adds the pair
// both ways in the first free slot (vis 0, warp -1; FUN_006772c0 ->
// FUN_00642920). {vis, warp}. `neighbours_pass`: as FUN_00677680 reads it
// while it makes the act's outdoor neighbours (the Frigid Highlands not yet
// linked to the Bloody Foothills).
std::pair<std::array<int, 8>, std::array<int, 8>> level_vis(const d2d::txt::Table& levels, const std::vector<Placed>& layout, int id, bool neighbours_pass = false);

// A placed outdoor level's generator input: its Vis (level_vis); the
// walkable ones (warp -1) that were placed are its neighbours.
OutdoorLevel outdoor_level(const d2d::txt::Table& levels, const std::vector<Placed>& layout, int id);

// An act 3 level's input: its layout's rects and, for the jungle, its cells.
OutdoorLevel act3_outdoor_level(const d2d::txt::Table& levels, const Act3Layout& layout, int id);

}  // namespace d2d::drlg
