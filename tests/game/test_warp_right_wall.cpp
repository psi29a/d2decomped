// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A warp on a right wall (tile orientation 11) stands its tile unit at the
// cell x 5 plus LvlWarp's 'r' row Offset (FUN_0066e1c0 -> FUN_0066af50('r')
// -> FUN_0061f310), and the client's click box is measured from that unit
// (FUN_00463ee0). Level::Warp::unit_x / unit_y must be that unit's subtile,
// not the 'l' row's: the Crystalline Passage's way down to the Glacial Trail
// (Ice Caves Down, id 74: 'l' Offset 0,5, 'r' 4,0) was left unclickable.
// Every warp of every level, over a few map seeds: its click spot is a tile
// unit (type 5) of its LvlWarp id. `--seeds N`: seeds 1..N (default 2: seed 2 has the Crystalline Passage's way
// down on a right wall, seed 1 the Glacial Trail's); `--seed S`: that map seed alone (issue #979's 2503578141: the
// Arreat Plateau's way into the Crystalline Passage, Barricade Down Wall id 71 on a right wall).
// Needs the data (SKIPs without D2_MPQ_DIR and the 1.14d patch installer).

#include <case_input.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <units.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <filesystem>

using namespace d2d::game;
namespace fs = std::filesystem;

int main(int argc, char** argv) try {
    std::int64_t first_seed = 1, last_seed = 2;
    if (argc == 3 && std::strcmp(argv[1], "--seeds") == 0) last_seed = d2d::test::arg_in<std::int64_t>(argv[2], 1, d2d::test::kMaxCases);
    if (argc == 3 && std::strcmp(argv[1], "--seed") == 0) first_seed = last_seed = d2d::test::arg_in<std::int64_t>(argv[2], 0, 0xffffffffLL);
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    int warps = 0, crystal = 0, failed = 0;
    for (std::int64_t seed = first_seed; seed <= last_seed; ++seed) {
        auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, std::uint32_t(seed));
        if (!data || !data->patched) { std::printf("SKIP: needs 1.14d's data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
        for (int id = 1; id <= 136; ++id) {
            const Level* level = data->level(id);
            if (!level) continue;
            for (const auto& warp : level->warps) {
                const int unit_x = int(std::floor(warp.unit_x * 5)), unit_y = int(std::floor(warp.unit_y * 5));
                const bool on_unit = std::ranges::any_of(level->units, [&](const d2d::drlg::Unit& unit) {
                    return unit.type == 5 && unit.id == warp.lvl_warp && unit.x == unit_x && unit.y == unit_y;
                });
                ++warps;
                if (id == d2d::rules::level_ids::kCrystallinePassage) ++crystal;
                if (on_unit) continue;
                ++failed;
                std::printf("FAIL seed %lld level %d warp to %d (LvlWarp %d, cell %g,%g): click spot %d,%d is no tile unit\n", static_cast<long long>(seed), id,
                            warp.destination, warp.lvl_warp, double(warp.x), double(warp.y), unit_x, unit_y);
            }
        }
    }
    std::printf("%d warps, %d in the Crystalline Passage, %d off their tile unit\n", warps, crystal, failed);
    if (failed != 0 || crystal == 0) return 1;
    std::printf("OK: every warp's click spot is its tile unit, a right wall's by LvlWarp's 'r' row\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_warp_right_wall: %s\n", error.what());
    return 1;
}
