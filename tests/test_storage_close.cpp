// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The stash, the Cube and a store beside the inventory (apps/d2d/panels/storage_close.hpp):
// the inventory's close button shuts the one that's up, as their mouse-up
// handlers in game.exe do (FUN_00489ac0, FUN_0048a190, FUN_00488b00);
// the panel keys pass or not as FUN_00453910 lets them, run by
// tools/emu/panel_keys.py (panel_keys_cases.inc); the stash's and the
// Cube's close buttons where FUN_00489980 / FUN_00489fb0 take them, run by
// tools/emu/storage_close.py (storage_close_cases.inc); the stash's most and
// where it's written, the gold box's start and Esc's close-all table, read by
// tools/emu/close_all_table.py (close_all_table_cases.inc).
#include "panels/storage_close.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <initializer_list>

int main() try {
    using d2d::client::InventoryCloseShuts;
    using d2d::client::inventory_close_shuts;
    assert(inventory_close_shuts(false, false, false) == InventoryCloseShuts::kInventory);
    assert(inventory_close_shuts(true, false, false) == InventoryCloseShuts::kStash);
    assert(inventory_close_shuts(false, true, false) == InventoryCloseShuts::kCube);
    assert(inventory_close_shuts(false, false, true) == InventoryCloseShuts::kStore);
    struct KeyCase { int raised, key, allowed; };
    const KeyCase key_cases[] = {
#include "panel_keys_cases.inc"
    };
    for (const auto& row : key_cases) {
        const bool refused = d2d::client::panel_key_refused(row.key, row.raised == 0x19, row.raised == 0x1a, row.raised == 0xc);
        if (refused == (row.allowed != 0))
            std::fprintf(stderr, "FAIL: UI 0x%x up, UI %d: d2d %s, game.exe %s\n", row.raised, row.key, refused ? "refuses" : "allows", row.allowed ? "allows" : "refuses");
        assert(refused != (row.allowed != 0));
    }
    struct HitCase { int kind, expansion, mouse_x, mouse_y, over; };
    const HitCase hit_cases[] = {
#include "storage_close_cases.inc"
    };
    for (const auto& row : hit_cases) {
        const bool over = row.kind == 1 ? d2d::client::over_stash_close(row.expansion != 0, row.mouse_x, row.mouse_y)
                                        : d2d::client::over_cube_close(row.mouse_x, row.mouse_y);
        if (over != (row.over != 0))
            std::fprintf(stderr, "FAIL: kind %d expansion %d (%d, %d): d2d %d, game.exe %d\n", row.kind, row.expansion, row.mouse_x, row.mouse_y, int(over), row.over);
        assert(over == (row.over != 0));
    }
    // Drawn where FUN_0048edf0 puts it.
    static_assert(d2d::client::stash_close(false).left == 80 + 0x113 && d2d::client::stash_close(false).bottom == 540 - 0x41);
    static_assert(d2d::client::stash_close(true).left == 80 + 0x110 && d2d::client::stash_close(true).bottom == 540 - 0x40);
    // FUN_0048edf0: the classic bank's quarters where the expansion's TradeStash's go.
    static_assert(d2d::client::stash_art_spot(0).left == 80 && d2d::client::stash_art_spot(0).bottom == 540 - 0xe0);
    static_assert(d2d::client::stash_art_spot(1).left == 80 + 0x100 && d2d::client::stash_art_spot(1).bottom == 540 - 0xe0);
    static_assert(d2d::client::stash_art_spot(3).left == 80 + 0x100 && d2d::client::stash_art_spot(3).bottom == 540 - 0x30);
    // FUN_00488100: a classic game's stash coin bottom foot - 0xf4, the expansion's foot - 0x1b8.
    static_assert(540 - 0x1b8 + d2d::client::stash_gold_drop(false) == 540 - 0xf4 && d2d::client::stash_gold_drop(true) == 0);
    static_assert(d2d::client::cube_close().left == 80 + 0x113 && d2d::client::cube_close().bottom == 540 - 0x41);
    // At 640x480 the left panels' x is 0 and their foot the screen's bottom (d2d_panel_draw_order).
    static_assert(d2d::client::stash_close(true, 0, 480).left == 0x110 && d2d::client::stash_close(true, 0, 480).bottom == 480 - 0x40);
    static_assert(d2d::client::stash_art_spot(2, 0, 480).left == 0 && d2d::client::stash_art_spot(2, 0, 480).bottom == 480 - 0x30);
    // FUN_0048edf0: the stash's most (FUN_00623460) at x + 0x4e, baseline foot - 0x19f; a classic
    // game's foot - 0xdb, as low again as its gold.
    static_assert(d2d::client::kStashGoldMax == 2500000);   // FUN_00623460: MOV EAX,0x2625a0; RET 4
    static_assert(d2d::client::stash_max_line(true).left == 80 + 0x4e && d2d::client::stash_max_line(true).bottom == 540 - 0x19f);
    static_assert(d2d::client::stash_max_line(false).bottom == 540 - 0xdb);
    static_assert(d2d::client::stash_max_line(false).bottom - d2d::client::stash_max_line(true).bottom == d2d::client::stash_gold_drop(false));
    // 0x454150: only a deposit (mode 3) starts with the gold carried.
    for (const int mode : { 0, 1, 2, 3, 4 }) assert(d2d::client::gold_box_starts_full(mode) == (mode == 3));
    // FUN_00456300's table (0x6d6378), which opening an NPC runs, and FUN_00623460's most, as
    // tools/emu/close_all_table.py read them (close_all_table_cases.inc).
    struct GameTable { int shuts[38]; long long stash_gold_max; int npc_row[38]; };
    const GameTable game = {
#include "close_all_table_cases.inc"
    };
    for (int ui_flag = 0; ui_flag < 38; ++ui_flag) {
        if (d2d::client::close_all_shuts(ui_flag) != (game.shuts[ui_flag] != 0))
            std::fprintf(stderr, "FAIL: UI 0x%x: d2d %d, game.exe %d\n", ui_flag, int(d2d::client::close_all_shuts(ui_flag)), game.shuts[ui_flag]);
        assert(d2d::client::close_all_shuts(ui_flag) == (game.shuts[ui_flag] != 0));
    }
    assert(d2d::client::kStashGoldMax == game.stash_gold_max);
    // Of d2d's panels, open_menu shuts these; the automap (10), the mini-panel (0x15) and the out-of-range stay.
    for (const int ui_flag : { 1, 2, 4, 0xf, 0x10, 0x16, 0x19, 0x1a, 0x24 }) assert(d2d::client::close_all_shuts(ui_flag));
    for (const int ui_flag : { -1, 10, 0x15, 0x26 }) assert(!d2d::client::close_all_shuts(ui_flag));
    // FUN_00453910 with the NPC's menu or speech up (UI 8's row at 0x711130): 2 or more refuses.
    for (int ui_flag = 0; ui_flag < 38; ++ui_flag) {
        if (d2d::client::kNpcDialogRow[ui_flag] != game.npc_row[ui_flag])
            std::fprintf(stderr, "FAIL: UI 8's row, UI 0x%x: d2d %d, game.exe %d\n", ui_flag, d2d::client::kNpcDialogRow[ui_flag], game.npc_row[ui_flag]);
        assert(d2d::client::kNpcDialogRow[ui_flag] == game.npc_row[ui_flag]);
        assert(d2d::client::npc_dialog_refuses(ui_flag, true) == (game.npc_row[ui_flag] >= 2));
        assert(!d2d::client::npc_dialog_refuses(ui_flag, false));
    }
    // The panel keys and mini-panel buttons d2d gates: refused; the automap passes.
    for (const int ui_flag : { 1, 2, 4, 9, 0xf, 0x15, 0x16, 0x24 }) assert(d2d::client::npc_dialog_refuses(ui_flag, true));
    assert(!d2d::client::npc_dialog_refuses(10, true));
    std::printf("OK: the inventory's close button shuts the stash, Cube or store; %zu panel keys, %zu close-button points as game.exe's\n",
                sizeof(key_cases) / sizeof(key_cases[0]), sizeof(hit_cases) / sizeof(hit_cases[0]));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_storage_close: %s\n", error.what());
    return 1;
}
