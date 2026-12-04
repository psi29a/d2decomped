// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A room that comes up after the room next door in another level shares its
// edge tiles (FUN_0066c370 -> FUN_0066e940) and can re-pick one
// (FUN_0066e740 -> FUN_0066d820, on the owner room's seed and DT1s). game.exe
// has one tile there, so the owner level's cell changes too, and its grid
// takes the patch if the room it lies in was up (FUN_0064c860). d2d keeps
// each such re-pick for the owner level (LevelState::repicked) and lays it
// again with them. The Cold Plains up after the Blood Moor re-pick none of its
// tiles (no level edge does: the shares there keep their tile), so the
// Blood Moor is laid again with one re-pick written in. Needs the game data;
// SKIPs without it.

#include <dt1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <spawning.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    const auto* plains = data->level(d2d::rules::level_ids::kColdPlains);
    if (!moor || !plains || !moor->assets || !plains->assets) { std::printf("SKIP: no Blood Moor or Cold Plains\n"); return D2D_TEST_SKIPPED; }
    assert(std::ranges::contains(plains->nearby, moor, &Level::Near::level));

    Spawning spawning;
    (void)populate_level(*data, spawning, *moor);                  // the Blood Moor's rooms up first
    (void)populate_level(*data, spawning, *plains);                // then the Cold Plains': they find the Blood Moor's edge
    auto& state = spawning.levels.at(moor);
    const auto by_plains = state.repicked.find(plains);
    assert(by_plains != state.repicked.end() && by_plains->second.empty());   // the Plains' lay looked, and re-picked none

    // A floor tile of the Blood Moor, and another of its DT1 with other subtile flags: what a re-pick would put there.
    const int width = moor->ds1.width();
    const d2d::drlg::Dt1File* file = nullptr;
    int old_index = -1, new_index = -1, at_x = -1, at_y = -1;
    const auto tile_index = [&](const d2d::dt1::Tile* tile, const d2d::drlg::Dt1File*& owner) {
        for (const auto& [head, archive] : moor->tile_dt1s.archive)
            for (std::size_t index = 0; index < archive->size(); ++index)
                if (&archive->tiles()[index] == tile) { owner = head; return int(index); }
        return -1;
    };
    for (int cell = 0; cell < int(moor->picks.size()) && new_index < 0; ++cell)
        for (const auto& pick : moor->picks[std::size_t(cell)]) {
            if (pick.layer != 1 || !pick.tile || pick.stamp != pick.tile) continue;
            old_index = tile_index(pick.tile, file);
            if (old_index < 0) continue;
            const auto& tiles = moor->tile_dt1s.archive.at(file)->tiles();
            for (std::size_t index = 0; index < tiles.size() && new_index < 0; ++index)
                if (tiles[index].subtile_flags != pick.tile->subtile_flags && tiles[index].type == pick.tile->type) new_index = int(index);
            if (new_index >= 0) { at_x = cell % width; at_y = cell / width; break; }
        }
    assert(file && new_index >= 0);
    const auto& tiles = moor->tile_dt1s.archive.at(file)->tiles();
    const auto* old_tile = &tiles[std::size_t(old_index)];
    const auto* new_tile = &tiles[std::size_t(new_index)];
    const auto cell = std::size_t(at_y) * std::size_t(width) + std::size_t(at_x);
    const auto orient = moor->picks[cell][0].orient;
    // Re-picked by a Plains room that came up after every Blood Moor room: its cell's room was up, so its grid is patched.
    state.repicked[plains].push_back({ at_x, at_y, 1, orient, 0, file, old_index, file, new_index, spawning.room_order.size() });
    relevel(const_cast<Level&>(*moor), state.order, &*data, &spawning);   // GameData owns its levels mutable
    const auto& now = moor->picks[cell];
    assert(std::ranges::any_of(now, [&](const Level::Pick& pick) { return pick.layer == 1 && pick.tile == new_tile && pick.stamp == old_tile; }));
    assert(std::ranges::none_of(now, [&](const Level::Pick& pick) { return pick.tile == old_tile; }));
    assert(std::ranges::any_of(moor->patches, [&](const Level::Patch& entry) { return entry.x == at_x && entry.y == at_y && entry.old_tile == old_tile && entry.tile == new_tile; }));
    // Its grid: the subtiles the new tile blocks and no other tile there does follow it.
    const int walk_width = width * 5;
    for (int k = 0; k < 25; ++k) {
        const auto walk = moor->tile_walk[std::size_t(at_y * 5 + 4 - k / 5) * std::size_t(walk_width) + std::size_t(at_x * 5 + k % 5)];
        assert((walk & new_tile->subtile_flags[std::size_t(k)]) == new_tile->subtile_flags[std::size_t(k)]);
    }
    std::printf("OK: a re-pick of a Blood Moor tile by a room next door draws there and patches its grid (%d, %d)\n", at_x, at_y);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
