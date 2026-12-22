// SPDX-License-Identifier: GPL-3.0-or-later
// The stash, the Cube and a store beside the inventory: what shuts them
// (docs/research/re/menu.md "The view with panels open"), and the stash's
// gold lines.
#pragma once

namespace d2d::client {

// What the inventory's close button shuts. game.exe draws the inventory
// with the stash, the Cube or a store open (FUN_00456ee0 runs FUN_0048edf0
// for UI 0x19, 0x1a, 0xc as for UI 1), and each one's mouse-up handler
// takes a release over the inventory's close button (FUN_00486e10), with
// nothing in the hand, as its own close: the stash's (FUN_00489ac0, UI 0x19
// at 0x489b54), the Cube's (FUN_0048a190, UI 0x1a at 0x48a208), a store's
// (FUN_00488b00 -> FUN_004b3ed0: UI 0xc and the NPC's UI 8).
enum class InventoryCloseShuts { kInventory, kStash, kCube, kStore };
[[nodiscard]] constexpr InventoryCloseShuts inventory_close_shuts(bool stash_open, bool cube_open, bool store_open) {
    if (stash_open) return InventoryCloseShuts::kStash;
    if (cube_open) return InventoryCloseShuts::kCube;
    if (store_open) return InventoryCloseShuts::kStore;
    return InventoryCloseShuts::kInventory;
}

// A close button's spot: buysellbtn 10 (11 held), bottom-left anchored.
struct StorageClose { int left, bottom; };
// The left panels' x (0x7a2858) and their foot (H + 0x7a285c) at 800x600; d2d passes the
// screen's own (screen.hpp panel_dx, panel_foot).
inline constexpr int kStoragePanelX = 80, kStoragePanelFoot = 540;

// The stash's close button (FUN_0048edf0 state 0xc): x + 0x113, bottom
// foot - 0x41 (FUN_00486b00); the expansion stash (FUN_0044dcc0, the
// game's expansion flag) x + 0x110, foot - 0x40. A press over it holds it
// (FUN_00492510: 0x7bce38, frame 11), a release over it shuts the stash
// (FUN_00489ac0, UI 0x19 at 0x489b86), a hand holding an item or not.
[[nodiscard]] constexpr StorageClose stash_close(bool expansion, int panel_x = kStoragePanelX, int foot = kStoragePanelFoot) {
    return { panel_x + (expansion ? 0x110 : 0x113), foot - (expansion ? 0x40 : 0x41) };
}
// The stash's art (FUN_0048edf0 states 0xc..0xd): the classic game's bank
// and the expansion's TradeStash (FUN_0044dcc0) alike, frame n at
// x + 0x100 * (n & 1), its bottom foot - 0xe0 (frames 0, 1) or foot - 0x30
// (2, 3), drawn by its bottom (FUN_004f6480: top = bottom - height).
[[nodiscard]] constexpr StorageClose stash_art_spot(int frame, int panel_x = kStoragePanelX, int foot = kStoragePanelFoot) {
    return { panel_x + ((frame & 1) != 0 ? 0x100 : 0), foot - (frame < 2 ? 0xe0 : 0x30) };
}
// The stash's gold (FUN_00488100 with 0): in a classic game the coin
// (bottom foot - 0xf4 against - 0x1b8), its box (foot - 0xf2 against
// - 0x1b6), the gold's baseline and Withdraw's (foot - 0x106 against
// - 0x1ca) all sit 0xc4 lower than the expansion's.
[[nodiscard]] constexpr int stash_gold_drop(bool expansion) { return expansion ? 0 : 0xc4; }
// Over it (FUN_00489980), every edge excluded: left .. left + 0x28,
// bottom - 0x23 .. bottom + 5. Oracle: tools/emu/storage_close.py.
[[nodiscard]] constexpr bool over_stash_close(bool expansion, int mouse_x, int mouse_y,
                                              int panel_x = kStoragePanelX, int foot = kStoragePanelFoot) {
    const StorageClose spot = stash_close(expansion, panel_x, foot);
    return mouse_x > spot.left && mouse_x < spot.left + 0x28 && mouse_y > spot.bottom - 0x23 && mouse_y < spot.bottom + 5;
}

// The Cube's close button (FUN_0048edf0 state 0xe): x + 0x113, bottom
// foot - 0x41. A press over it holds it (FUN_004927c0: 0x7bce40, frame
// 11), a release over it shuts the Cube (FUN_0048a190 -> FUN_0048a050:
// UI 0x1a, and C->S 0x4f {0x17} once), a hand holding an item or not.
[[nodiscard]] constexpr StorageClose cube_close(int panel_x = kStoragePanelX, int foot = kStoragePanelFoot) {
    return { panel_x + 0x113, foot - 0x41 };
}
// Over it (FUN_00489fb0), every edge excluded: x + 0x113 .. x + 0x13b,
// foot - 100 .. foot - 0x3c. Oracle: tools/emu/storage_close.py.
[[nodiscard]] constexpr bool over_cube_close(int mouse_x, int mouse_y, int panel_x = kStoragePanelX, int foot = kStoragePanelFoot) {
    return mouse_x > panel_x + 0x113 && mouse_x < panel_x + 0x13b && mouse_y > foot - 100 && mouse_y < foot - 0x3c;
}

// The most the stash holds (FUN_00623460: 2,500,000, whatever the player).
inline constexpr long long kStashGoldMax = 2500000;
// Its line (FUN_0048edf0 states 0xc / 0xd, 0x48f271..0x48f2e4): string 0xfd3
// formatted with it, colour 0, at x + 0x4e, baseline foot - 0x19f; a classic
// game's foot - 0xdb, stash_gold_drop lower.
[[nodiscard]] constexpr StorageClose stash_max_line(bool expansion, int panel_x = kStoragePanelX, int foot = kStoragePanelFoot) {
    return { panel_x + 0x4e, foot - (expansion ? 0x19f : 0xdb) };
}
// The gold box (0x454150) opens with all the gold carried for a deposit
// (mode 3: stat 0xe to the amount box's slot +0x38), empty otherwise.
[[nodiscard]] constexpr bool gold_box_starts_full(int mode) { return mode == 3; }

// The UIs Esc's close-all (FUN_00456300) shuts: the dwords at 0x6d6378, one
// per UI flag. Opening an NPC (FUN_004b66b0) runs it too, ECX = EDX = 0
// (0x4b6709..0x4b6712): not the automap (10), the cursor left where it is.
inline constexpr bool kCloseAllShuts[38] = { false, true, true, true, true, true, false, false, false, true,
                                             false, true, true, true, false, true, true, false, true, false,
                                             true, false, true, true, true, true, true, true, true, true,
                                             true, true, true, true, false, false, true, true };
[[nodiscard]] constexpr bool close_all_shuts(int ui_flag) { return ui_flag >= 0 && ui_flag < 38 && kCloseAllShuts[ui_flag]; }

// The UIs the panel keys and the mini-panel's buttons open.
inline constexpr int kUiInventory = 1, kUiCharacter = 2, kUiSkillTree = 4;
// Does game.exe let that panel open with the stash, the Cube or a store up?
// FUN_00455f20 asks FUN_00453910, which reads the table at 0x711130 (row:
// the UI up, column: the one opening; 2 refuses): the stash's (0x710a10)
// and the Cube's (0x710aa8) rows refuse UI 1, 2 and 4, a store's (0x710090)
// refuses 2 and 4 and passes 1. Oracle: tools/emu/panel_keys.py.
[[nodiscard]] constexpr bool panel_key_refused(int panel_ui, bool stash_open, bool cube_open, bool store_open) {
    const bool right_or_char = panel_ui == kUiInventory || panel_ui == kUiCharacter || panel_ui == kUiSkillTree;
    if (!right_or_char) return false;
    if (stash_open || cube_open) return true;
    return store_open && panel_ui != kUiInventory;
}

// The UIs the same check refuses with an NPC's menu or speech up: its UI 8
// (FUN_004b66b0 raises it, 0x4b687e; the speech's end, FUN_004b6a30, shuts it
// or brings the menu back) has the row at 0x70fec8, and 2 or more refuses.
// The automap (10) passes. Read by tools/emu/close_all_table.py.
inline constexpr int kNpcDialogRow[38] = { 0, 2, 2, 2, 2, 0, 0, 0, 3, 2, 0, 2, 0, 2, 3, 2, 2, 0, 3, 0,
                                           3, 3, 3, 3, 2, 3, 3, 3, 3, 3, 3, 0, 2, 2, 2, 0, 2, 2 };
[[nodiscard]] constexpr bool npc_dialog_refuses(int ui_flag, bool npc_dialog_up) {
    return npc_dialog_up && ui_flag >= 0 && ui_flag < 38 && kNpcDialogRow[ui_flag] >= 2;
}
inline constexpr int kUiGameMenu = 9, kUiQuestLog = 0xf, kUiMiniPanel = 0x15, kUiParty = 0x16, kUiHireling = 0x24;

} // namespace d2d::client
