// SPDX-License-Identifier: GPL-3.0-or-later
#include "merc_sheet.hpp"

#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <utility>

namespace d2d::rules {

// FUN_0048a990. Every value starts blue (3) above its base stat
// (FUN_006253b0) and red (1) below it: the merc's worn lists and its
// states' lists add to the unit's, so its gear's and states' strength,
// dexterity, resistances and their caps, the armor's own defense (stat 31)
// and a weapon's mindam (stat 21) count. Then per value:
// damage blue for a damage % (stats 25 + 18) above 0, red below; the last
// element pair set (fire 48 / 49 red, lightning 50 / 51 colour 9, magic
// 52 / 53 and cold 54 / 55 blue), then poison 57 / 58 green. Defense blue
// with an armblue state (FUN_0063a550). A resistance blue with its blue
// state (rfblue FUN_0063a570, rlblue 0063a5b0, rcblue 0063a590, rpblue
// 0063a5d0), red with its red one (0063a610, 0063a650, 0063a630,
// 0063a670); gold (4) when clamped at -100 it meets its cap, 75 + its max
// stat at most 95, red below 0. Life blue above its stat 7. Experience,
// level and next have no bonus.
std::array<int, 12> merc_sheet_colours(const MercSheetUnit& unit) {
    const auto stat = [&](int id) { return unit.gear ? (*unit.gear)[std::size_t(id)] : std::int64_t{ 0 }; };
    const auto above = [](std::int64_t added) { return added > 0 ? 3 : added < 0 ? 1 : 0; };
    std::array<int, 12> colour{};
    colour[3] = above(stat(0));
    colour[4] = above(stat(2));
    colour[5] = above(unit.weapon_min + stat(21));
    if (const auto percent = stat(25) + stat(18); percent != 0) colour[5] = above(percent);
    for (const auto& [low, element_colour] : { std::pair{ 48, 1 }, std::pair{ 50, 9 }, std::pair{ 52, 3 }, std::pair{ 54, 3 } })
        if (stat(low) != 0 || stat(low + 1) != 0) colour[5] = element_colour;
    if (stat(57) != 0 || stat(58) != 0) colour[5] = 2;
    colour[6] = (unit.blue & kPanelDefense) ? 3 : above(unit.armor_defense + stat(31));
    constexpr std::array<std::pair<int, std::uint8_t>, 4> kResists{ { { 39, kPanelFire }, { 41, kPanelLightning }, { 43, kPanelCold }, { 45, kPanelPoison } } };
    constexpr std::array<std::size_t, 4> kResistBox{ 7, 9, 8, 10 };   // the screen's order is fire, cold, lightning, poison
    for (std::size_t index = 0; index < kResists.size(); ++index) {
        const auto [res_stat, bit] = kResists[index];
        int shown = above(stat(res_stat));
        if (unit.blue & bit) shown = 3;
        if (unit.red & bit) shown = 1;
        const int value = std::max(unit.res[index], -100);
        if (value >= std::min<std::int64_t>(75 + stat(res_stat + 1), 95)) shown = 4;
        else if (value < 0) shown = 1;
        colour[kResistBox[index]] = shown;
    }
    colour[11] = unit.max_life > unit.base_life ? 3 : 0;
    return colour;
}

}  // namespace d2d::rules
