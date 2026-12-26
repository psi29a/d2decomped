// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// How units are drawn on real 1.14d data. A monster's shadow, by its
// MonStats2 row (FUN_004aedd0); the states that fade a player (FUN_004db360).
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <npc.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>

namespace fs = std::filesystem;
using namespace d2d::game;

// SKIPs without the game data.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir) { std::printf("SKIP: D2_MPQ_DIR\n"); return D2D_TEST_SKIPPED; }
    const fs::path data_dir = mpq_dir;
    constexpr const char* kArchives[] = { "d2data.mpq", "d2exp.mpq", "d2char.mpq" };   // open_game_data needs all three
    for (const char* name : kArchives)
        if (!d2d::install::find_file(data_dir, name)) { std::printf("SKIP: no %s\n", name); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (data && !data->patched) { std::printf("SKIP: no 1.14d patch data\n"); return D2D_TEST_SKIPPED; }
    assert(data);
    // Fade's state, by its skill's passivestat 181.
    const std::string_view faded[] = { "fade" }, plain[] = { "holyshield" };
    assert(data->fades(faded) && !data->fades(plain));
    // MonStats2 Shadow: a wraith casts none, a zombie does.
    const auto shadow_of = [&](std::string_view id) {
        const auto found = std::ranges::find(data->mon_npc, id, &Npc::id);
        assert(found != data->mon_npc.end());
        return found->shadow;
    };
    assert(!shadow_of("wraith1") && !shadow_of("willowisp1") && shadow_of("zombie1") && shadow_of("fallen1"));
    std::printf("OK: units as game.exe draws them\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
