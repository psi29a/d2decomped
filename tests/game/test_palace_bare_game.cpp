// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Spawning::quest_records off, as tools/emu's bare games have no quest records (objgroups.py QUEST_STUBS):
// a2q4's palace InitFns (18 0x5448b0, 19 0x5448e0) make nothing, so they take no game seed steps.
// Lut Gholein (level 40), map seed 1, Normal, its rooms populated in list order: NPC 175 at 146,200 has the
// seed game.exe gives it (`uv run python diff_drlg.py 1-1 40 npcs`). With the records on, the palace makes
// step the game seed first and it differs. Needs the game data; SKIPs without it.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <spawning.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <vector>

namespace fs = std::filesystem;

namespace {

std::uint32_t npc_seed(d2d::game::GameData& game, bool quest_records) {
    constexpr int kLutGholein = 40, kNpc = 175, kAtX = 146, kAtY = 200;
    d2d::game::set_map_seed(game, 1, 0);
    const auto town = d2d::game::build_level(game, *game.builder, kLutGholein);
    assert(town);
    auto spawning = d2d::game::start_spawning(game, 0);
    spawning.quest_records = quest_records;
    std::vector<std::size_t> newest_first(town->rooms.size());
    for (std::size_t i = 0; i < newest_first.size(); ++i) newest_first[i] = newest_first.size() - 1 - i;
    d2d::game::populate_level(game, spawning, *town, newest_first);
    for (const auto& npc : town->npcs)
        if (npc.hc_idx == kNpc && int(npc.x * 5) == kAtX && int(npc.y * 5) == kAtY) return npc.seed.low;
    return 0;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto game = d2d::game::load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 1);
    assert(game);
    if (!game->patched) { std::puts("SKIP: not 1.14d's data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }

    const std::uint32_t bare = npc_seed(*game, false);
    assert(bare == 0xdfadce5a);
    const std::uint32_t with_records = npc_seed(*game, true);
    assert(with_records != 0 && with_records != bare);
    std::puts("OK: a bare game's palace InitFns make nothing; NPC 175's seed as game.exe's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_palace_bare_game: %s\n", error.what());
    return 1;
}
