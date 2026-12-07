// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A level warp under the cursor (FUN_00454f30's unit type 5; cursor-units.md
// "The name over a unit"): its name is the destination's LevelWarp, the Den's
// 0x13de / 0x13dd by its quest; kept at the tile unit plus the middle of the
// LvlWarp select box; none past 100 (FUN_006416d0). Its room's warp record
// lights (FUN_0066ab90): the lit tiles, flag 8 from the start (FUN_0066e360),
// show and the normal ones hide. The data part SKIPs without the game.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <warp_label.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    using d2d::rules::warp_label_spot;
    // 0x4553ff..0x45541f: x + SelectX + SelectDX >> 1, y + SelectY + SelectDY >> 1.
    static_assert(warp_label_spot(100, 200, { -30, -60, 60, 40 }) == std::array{ 100, 160 });
    static_assert(warp_label_spot(0, 0, { 5, -7, 61, 21 }) == std::array{ 35, 3 });   // odd sizes round down
    // 0x455444..0x45545b: only the Den has its own, by its quest.
    static_assert(d2d::rules::warp_label_string(d2d::rules::level_ids::kDenOfEvil, true) == 0x13de);
    static_assert(d2d::rules::warp_label_string(d2d::rules::level_ids::kDenOfEvil, false) == 0x13dd);
    static_assert(d2d::rules::warp_label_string(d2d::rules::level_ids::kBloodMoor, true) == 0);
    // FUN_006416d0 with a tile's 0 and the player's 2: 101 subtiles straight out is 100 (named), 102 is 101 (not).
    assert(d2d::rules::unit_range(101, 0, 0, 2) == 100 && d2d::rules::unit_range(102, 0, 0, 2) > d2d::rules::kWarpLabelRange);
    assert(d2d::rules::unit_range(0, -101, 0, 2) <= d2d::rules::kWarpLabelRange);

    // A record lit: its lit list shows, its normal one hides; a tile on no list keeps its flag.
    const Level::Pick normal{ .layer = 1, .orient = 0, .tile = nullptr, .hidden = false, .warp_room = 3, .warp_id = 12 };
    const Level::Pick lit{ .layer = 1, .orient = 0, .tile = nullptr, .hidden = true, .warp_room = 3, .warp_id = 12, .warp_lit = true };
    const Level::Pick plain{ .layer = 1, .orient = 0, .tile = nullptr, .hidden = true };
    static_assert(!Level::hidden_now(Level::Pick{ .layer = 1, .orient = 0, .tile = nullptr, .warp_room = 3, .warp_id = 12 }, false));
    assert(!Level::hidden_now(normal, false) && Level::hidden_now(normal, true));
    assert(Level::hidden_now(lit, false) && !Level::hidden_now(lit, true));
    assert(Level::hidden_now(plain, false) && Level::hidden_now(plain, true));

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: the data part needs 1.14d's (D2_PATCH_INSTALLER)\n"); return 0; }
    // The texts: Levels.txt LevelWarp keys, the Den's two by id (string.tbl).
    assert(data->level_warp_names.at(d2d::rules::level_ids::kColdPlains) == "To The Cold Plains");
    assert(string_id(*data, 0x13de) == "To The Den of Evil" && string_id(*data, 0x13dd) == "To The Cave Level 1");
    // The Blood Moor's way into the Den: a hidden lit warp, its 2x2 lit floor on its room's record, hidden till hovered.
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor && !moor->picks.empty());
    const Level::Warp* den = nullptr;
    for (const auto& warp : moor->warps) if (warp.destination == d2d::rules::level_ids::kDenOfEvil) den = &warp;
    assert(den && den->lit && den->room >= 0 && den->lvl_warp >= 0);
    int lit_count = 0, normal_count = 0;
    for (const auto& cell : moor->picks)
        for (const auto& pick : cell) {
            if (pick.warp_room != den->room || pick.warp_id != den->lvl_warp) continue;
            if (pick.warp_lit) {
                ++lit_count;
                assert(pick.layer == 1 && pick.hidden && !Level::hidden_now(pick, true));
            } else {
                ++normal_count;
                assert(Level::hidden_now(pick, true));
            }
        }
    std::printf("Den entrance: room %d, LvlWarp %d, %d lit tiles, %d normal\n", den->room, den->lvl_warp, lit_count, normal_count);
    assert(lit_count == 4 && normal_count > 0);
    std::printf("OK: a warp's name, its spot and its record's lit tiles\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_warp_label: %s\n", error.what());
    return 1;
}
