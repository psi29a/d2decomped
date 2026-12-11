// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A level warp under the cursor (FUN_00454f30's unit type 5; cursor-units.md
// "The name over a unit"): its name is the destination's LevelWarp, the Den's
// 0x13de / 0x13dd by its quest; kept at the tile unit plus the middle of the
// LvlWarp select box; none past 100 (FUN_006416d0). Its room's warp record
// lights (FUN_0066ab90): the lit tiles, flag 8 from the start (FUN_0066e360),
// show and the normal ones hide. Against a drawn unit under the cursor
// (FUN_00467ac0, rules::warp_takes_cursor) the warp beats objects and items,
// ties players and monsters on its distance from the player, loses to a dead
// player, and a door between the player and it keeps the cursor; units weigh
// against each other the same way (rules::cursor_prefers). Doors and the
// others need no data. The data part SKIPs without the game.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <warp_label.hpp>

#include <array>
#include <cassert>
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
    // FUN_00453e70 (0x453e7d..0x453e9f): a level's own name, the Den's 0x13b8 / 0x13b7 by the same test.
    static_assert(d2d::rules::level_title_string(d2d::rules::level_ids::kDenOfEvil, true) == 0x13b8);
    static_assert(d2d::rules::level_title_string(d2d::rules::level_ids::kDenOfEvil, false) == 0x13b7);
    static_assert(d2d::rules::level_title_string(d2d::rules::level_ids::kBloodMoor, false) == 0);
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

    // The pick (0x711f98's ranks; FUN_004673c0's squared pixels; FUN_00467250 for a door).
    using d2d::rules::CursorUnit;
    using d2d::rules::warp_takes_cursor;
    constexpr std::array<int, 2> player{ 10, 10 }, warp_at{ 20, 10 };
    static_assert(warp_takes_cursor(CursorUnit{ .rank = -6, .apart = 0 }, 1000, warp_at, player));        // an object, however near
    static_assert(warp_takes_cursor(CursorUnit{ .rank = -4, .apart = 0 }, 1000, warp_at, player));        // an item
    static_assert(!warp_takes_cursor(CursorUnit{ .rank = 1, .apart = 5000 }, 10, warp_at, player));       // a dead player
    static_assert(warp_takes_cursor(CursorUnit{ .rank = 0, .apart = 500 }, 400, warp_at, player));        // a monster farther off
    static_assert(!warp_takes_cursor(CursorUnit{ .rank = 0, .apart = 400 }, 500, warp_at, player));       // ... or nearer
    static_assert(!warp_takes_cursor(CursorUnit{ .rank = 0, .apart = 400 }, 400, warp_at, player));       // a tie: the unit kept
    // A door across x at 15 stands between the player (10) and the warp (20): it keeps the cursor; at 25 not.
    static_assert(!warp_takes_cursor(CursorUnit{ .rank = -6, .object = true, .door = true, .sub_x = 15, .sub_y = 3 }, 0, warp_at, player));
    static_assert(warp_takes_cursor(CursorUnit{ .rank = -6, .object = true, .door = true, .sub_x = 25, .sub_y = 3 }, 0, warp_at, player));
    static_assert(warp_takes_cursor(CursorUnit{ .rank = -6, .object = true, .door = true, .sub_x = 20, .sub_y = 3 }, 0, warp_at, player));   // strictly between
    // Across y (Orientation 1): the y's are the same, so never between; open (mode not 0), it keeps the cursor.
    static_assert(warp_takes_cursor(CursorUnit{ .rank = -6, .object = true, .door = true, .door_on_y = true, .sub_x = 15, .sub_y = 10 }, 0, warp_at, player));
    static_assert(!warp_takes_cursor(CursorUnit{ .rank = -6, .object = true, .door = true, .door_open = true, .sub_x = 25 }, 0, warp_at, player));
    // Two units under the cursor: an item drawn over a nearer monster loses to it; a monster in a closed door's
    // way loses to the door, one on the player's side of it doesn't; two objects by rank and distance only.
    using d2d::rules::cursor_prefers;
    constexpr CursorUnit monster{ .apart = 900, .sub_x = 20, .sub_y = 10 }, item{ .rank = -4, .apart = 100 };
    static_assert(cursor_prefers(monster, item, player) && !cursor_prefers(item, monster, player));
    static_assert(cursor_prefers(CursorUnit{ .apart = 800 }, monster, player) && !cursor_prefers(CursorUnit{ .apart = 900 }, monster, player));
    constexpr CursorUnit door{ .rank = -6, .apart = 2000, .object = true, .door = true, .sub_x = 15, .sub_y = 10 };
    static_assert(cursor_prefers(door, monster, player) && !cursor_prefers(monster, door, player));
    constexpr CursorUnit near_monster{ .apart = 2500, .sub_x = 12, .sub_y = 10 };
    static_assert(!cursor_prefers(door, near_monster, player) && cursor_prefers(near_monster, door, player));
    static_assert(cursor_prefers(CursorUnit{ .rank = -6, .apart = 1000, .object = true }, door, player));
    std::printf("OK: the warp against the unit under the cursor\n");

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
