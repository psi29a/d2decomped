// SPDX-License-Identifier: GPL-3.0-or-later
// The Hireling screen's value colours (FUN_0048a990).
#pragma once

#include <combat.hpp>

#include <array>
#include <cstdint>

namespace d2d::rules {

// What the colours read off the merc: the stats its worn lists and states add, its armor's
// own defense, its weapon's Weapons.txt mindam, its states' PanelColour
// bits, its resistances as shown (fire, lightning, cold, poison), its most
// life and its level's.
struct MercSheetUnit {
    const StatSum* gear = nullptr;
    std::int64_t armor_defense = 0, weapon_min = 0;
    std::uint8_t blue = 0, red = 0;
    std::array<int, 4> res{};
    int max_life = 0, base_life = 0;
};

// Each value's colour in the screen's order: experience, level, next,
// strength, dexterity, damage, defense, fire, cold, lightning, poison, life.
std::array<int, 12> merc_sheet_colours(const MercSheetUnit& unit);

}  // namespace d2d::rules
