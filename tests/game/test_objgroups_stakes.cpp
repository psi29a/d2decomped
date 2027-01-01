// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// PopulateFn 7 (FUN_00551200): Act 1's staked corpses (CorpseOnStick, 57 or 58) at the points of one of four
// layouts (0x731eb4, counts copied in at startup by LAB_006caf30). The Dark Wood (level 5), map seed 2, Normal:
// the room at 48,40 as game.exe populates it (tools/emu objgroups.py through
// `uv run python diff_drlg.py 2-2 5 objgroups`): two stakes, then the hidden stash its next group makes, and the
// object seed after. Needs the game data; SKIPs without it.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <spawning.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <vector>

namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto game = d2d::game::load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 1);
    assert(game);
    if (!game->patched) { std::puts("SKIP: not 1.14d's data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    constexpr int kDarkWood = 5;
    d2d::game::set_map_seed(*game, 2, 0);
    const auto level = d2d::game::build_level(*game, *game->builder, kDarkWood);
    assert(level);
    auto spawning = d2d::game::start_spawning(*game, 0);
    d2d::game::populate_level(*game, spawning, *level);
    const auto& group_rooms = spawning.levels[level.get()].group_rooms;
    const d2d::game::GroupRoom* staked = nullptr;
    for (std::size_t i = 0; i < level->rooms.size(); ++i)
        if (level->rooms[i].x == 48 && level->rooms[i].y == 40) staked = &group_rooms[i];
    assert(staked);
    const std::vector<std::array<int, 3>> want{ { 58, 242, 228 }, { 57, 247, 231 }, { 155, 259, 209 } };
    assert(staked->made == want);
    assert(staked->rgn == 0xf22f8e0d);
    std::puts("OK: the Dark Wood's staked corpses where game.exe puts them (FUN_00551200)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_objgroups_stakes: %s\n", error.what());
    return 1;
}
