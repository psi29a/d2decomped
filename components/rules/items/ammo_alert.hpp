// SPDX-License-Identifier: GPL-3.0-or-later
// The hands' ammunition alerts: the icons at the screen's top right
// (Panel\Invwarn) for a bow without its quiver and a stack running low
// (FUN_00497e00, FUN_00497c50; docs/research/re/char-panel.md "Ammunition
// alerts"). Checked against game.exe's own code by
// tools/emu/ammo_alerts.py (tests/test_ammo_alerts.cpp).
#pragma once

#include "rules.hpp"

#include <d2s_items.hpp>

#include <array>
#include <span>
#include <string>
#include <vector>

namespace d2d::rules {

// What the alert asks of one hand's item (all zero: the hand is empty).
struct AmmoHand {
    bool item = false;     // something is held there
    bool shoots = false;   // its ItemTypes row's Shoots is set
    bool fits = false;     // the other hand's item is of that type
    int warning = 0;       // Items qntwarning (a byte)
    int quantity = 0;      // stat 0x46
    bool magic = false;    // quality 4..9
    std::string code;
};

// One of the player's items, as the stack's total asks it.
struct AmmoStack {
    int page = 0xff;       // 0 the inventory, 0xff worn
    int quantity = 0;      // stat 0x46
    std::string code;
};

// The facts for `item` (null: empty), with `other` in the other hand.
[[nodiscard]] AmmoHand ammo_hand(const Tables& tables, const d2d::d2s::Item* item, const d2d::d2s::Item* other);
// The player's items as stacks.
[[nodiscard]] std::vector<AmmoStack> ammo_stacks(std::span<const d2d::d2s::Item> items);

// One icon: its Invwarn frame, drawn bottom-left anchored at x, bottom.
struct AmmoIcon {
    int frame = 0, x = 0, bottom = 0;
};

// The icons to draw, in draw order: `hands` right (slot 4), then left (5).
// `automap`: UI 10 is up; `hostile`: a player is hostile to us.
[[nodiscard]] std::vector<AmmoIcon> ammo_icons(const std::array<AmmoHand, 2>& hands, std::span<const AmmoStack> stacks, int screen_width, bool automap, bool hostile);

// The hostile picture (FUN_00496b10): its left and bottom, below the automap's lines while that's up.
struct HostileIcon { int left, bottom; };
[[nodiscard]] constexpr HostileIcon hostile_icon(int screen_width, bool automap) { return { screen_width - 0x3a, 0x2d + (automap ? 0x46 : 0) }; }

}  // namespace d2d::rules
