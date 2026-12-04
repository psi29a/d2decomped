// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A floor entry's draw group (flags >> 14 & 7) is its DS1 layer + 1, each sharer's OR'd in (FUN_0066db20); the
// floor pass (FUN_004de730) walks a near room's array in index order, group 1 then 2. Every floor pick a room of
// the Blood Moor lists (Level::room_tiles) carries one of those groups, or 3 for a tile two layers share, and
// both groups' tiles are there to draw. Needs the game data.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>

#include <array>
#include <cassert>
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
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    const Level* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor && !moor->room_tiles.empty());
    int listed = 0;
    std::array<int, 4> by_group{};
    for (const auto& lists : moor->room_tiles)
        for (const auto& tile : lists[0]) {
            const auto& pick = moor->shown()[tile.cell][tile.pick];
            assert(pick.layer == 1 && pick.group >= 1 && pick.group <= 3);
            ++by_group[pick.group];
            ++listed;
        }
    assert(listed > 0 && by_group[1] > 0 && by_group[2] > 0);
    std::printf("floor groups ok: %d listed, group 1 %d, 2 %d, shared 3 %d\n", listed, by_group[1], by_group[2], by_group[3]);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_floor_groups: %s\n", error.what());
    return 1;
}
