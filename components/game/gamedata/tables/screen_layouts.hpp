// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>

namespace d2d::game {

// The panels' places on the in-game screen, from inventory.txt's and belts.txt's rows for one
// resolution: GameData's own are the 800x600 rows, GameData::small_screen the 640x480 ones. game.exe
// reads inventory.txt record + 0x10 x the resolution flag DAT_007a5218 (FUN_0065c1f0) and belts.txt
// row + 7 x it (FUN_00660cb0); the grids' sizes are the same in both.
struct ScreenLayouts {
    // belts.txt rows by armor.txt `belt` index: box count and boxes 1..16
    // {left, right, top, bottom}. Index 2 ("default") when no belt is worn.
    struct Belt { int boxes = 4; std::array<std::array<int, 4>, 16> box{}; };
    std::array<Belt, 7> belts{};
    struct InvLayout {
        int panel_x = 400, panel_y = 60;
        int grid_x = 0, grid_y = 0, box_w = 29, box_h = 29;
        int cols = 0, rows = 0;                     // gridX, gridY
        std::array<std::array<int, 4>, 11> slots{};   // by body slot 1..10: x, y, w, h
    };
    std::array<InvLayout, 7> inv_layout{};            // by d2s class
    // Stash: inventory.txt "Bank Page 1" / "Bank Page2" (classic, 6x4), "Big Bank Page 1" / "Big Bank Page2"
    // (expansion, 6x8) grids; art PANEL\bank / PANEL\TradeStash (game.exe
    // loads the latter only for expansion games, FUN_00489e50), drawn in
    // the left-panel spot like the char panel (0x48f1a4).
    std::array<InvLayout, 2> stash_layout{};          // [expansion]
    // A trade with another player: inventory.txt "Trade Page 1" / "Trade Page 1-2" (their
    // offer, top) and "Trade Page 2" / "Trade Page 2-2" (ours), 10x4 each; art PANEL\trade
    // (FUN_00489360), the left-panel spot.
    std::array<InvLayout, 2> trade_layout{};          // [0] theirs, [1] ours
    // Horadric Cube: inventory.txt "Transmogrify Box Page 1" / "Transmogrify Box2" (3x4), art
    // PANEL\supertransmogrifier (FUN_0048a4b0), same left-panel spot
    // (panel 0xe, 0x48eeca).
    InvLayout cube_layout{};
    InvLayout merc_layout{};                          // inventory.txt "Hireling" / "Hireling2": the Hireling screen's body slots
};

}  // namespace d2d::game
