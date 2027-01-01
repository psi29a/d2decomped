// SPDX-License-Identifier: GPL-3.0-or-later
// How a level is made: the builder's own MPQ handles and DRLG tables, its
// steps, and where each act's levels sit. A file that only reads a Level
// includes level.hpp.
#pragma once

#include "gamedata.hpp"
#include "level.hpp"

#include <drlg.hpp>
#include <dt1.hpp>
#include <monsters.hpp>
#include <mpq.hpp>
#include <outdoor.hpp>
#include <outdoor_data.hpp>
#include <tile_pick.hpp>
#include <txt.hpp>

#include <array>
#include <cstddef>
#include <cstdlib>
#include <future>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

namespace d2d::game {

// Levels.txt cmon1..4 / cpct1..4 / camt1..4 of one row (FUN_0046c460 reads them at record +0xcc).
template <class Text> std::array<Level::Critter, 4> level_critters(const d2d::rules::Monsters& monsters, Text&& text) {
    std::array<Level::Critter, 4> out{};
    for (std::size_t slot = 0; slot < out.size(); ++slot) {
        const std::string id(text("cmon" + std::to_string(slot + 1)));
        out[slot] = { id.empty() ? -1 : monsters.row(id), std::atoi(std::string(text("cpct" + std::to_string(slot + 1))).c_str()),
                      std::atoi(std::string(text("camt" + std::to_string(slot + 1))).c_str()) };
    }
    return out;
}

// The level builder (GameData::builder): one build at a time, on its own MPQ
// handles and its own DRLG tables (the generator caches DT1 heads in them).
struct GameData::LevelBuilder {
    std::mutex mutex;                                       // held for a whole build; `mpqs` and `act1` are its
    std::optional<d2d::mpq::Stack> mpqs;
    std::unique_ptr<d2d::drlg::OutdoorAssets> act1;     // the act's DRLG tables (load_scene's, handed over)
    // What load_npcs read that a build needs: objects.txt (and its rows by
    // Id), Levels.txt, SoundEnviron.txt.
    d2d::txt::Table objects, levels, sound_env;
    std::unordered_map<std::string, std::size_t> obj_row;
    std::map<int, std::future<std::unique_ptr<Level>>> jobs;   // the main thread's: builds under way
};

LevelDt1s load_level_dt1s(const GameData& game_data, Level& level, d2d::mpq::Stack& mpqs, d2d::drlg::OutdoorAssets& assets);
std::size_t set_level_tiles(Level& level, const d2d::drlg::OutdoorAssets& assets, const LevelDt1s& dt1s,
                            const std::vector<d2d::drlg::Outdoor::RoomSeed>& made, const std::vector<d2d::drlg::PlainRoom>& plain,
                            std::vector<std::string>& notes);
bool build_outdoor(const GameData& game_data, d2d::mpq::Stack& mpqs, d2d::drlg::OutdoorAssets& assets, Level& level);
bool build_maze(const GameData& game_data, d2d::mpq::Stack& mpqs, d2d::drlg::OutdoorAssets& assets, Level& level, std::size_t row);
std::unique_ptr<Level> build_level(const GameData& game_data, GameData::LevelBuilder& builder, int id);
void place_objects(const GameData& game_data, GameData::LevelBuilder& builder, Level& level);
std::unique_ptr<Level> finish_job(std::future<std::unique_ptr<Level>>& job, int id);

// The acts' layouts (GameData::layouts): where each act's levels sit, in act tiles, and the
// miniature towns' DT1 heads. Behind a pointer in GameData, so a file that doesn't build
// levels needn't parse drlg.
struct ActLayouts {
    std::vector<d2d::drlg::Placed> act1_layout;        // where act 1's levels sit (act tiles)
    std::vector<d2d::drlg::Placed> act2_layout;        // act 2's (its own act tiles: the acts overlap)
    d2d::drlg::Act3Layout act3_layout;                 // act 3's, and its jungle's cells
    std::vector<d2d::drlg::Placed> act4_layout;        // act 4's
    std::vector<d2d::drlg::Placed> act5_layout;        // act 5's
    // The prest_automap levels but the miniature towns (level_ids::kMiniatureTowns): their
    // LvlTypes row's DT1 heads (drlg load_room_dt1s, in the builder's act1
    // tables), so preset_rooms picks their tiles as game.exe (FUN_0066d820).
    std::map<int, d2d::drlg::RoomDt1s> prest_automap_dt1s;
    // The layout level `id`'s act placed it in (empty for acts not laid out).
    [[nodiscard]] const std::vector<d2d::drlg::Placed>& layout_of(int id) const;
};

}  // namespace d2d::game
