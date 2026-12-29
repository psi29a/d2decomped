// SPDX-License-Identifier: GPL-3.0-or-later
// Which picture an item shows (FUN_004dabc0). docs/research/re/gfx.md
// "Item pictures"; checked by tools/emu/item_art.py.
#pragma once

#include "rules.hpp"

#include <string_view>

namespace d2d::rules {

// The inventory's picture: `own` its unique's or set item's invfile, `row` that row, `picture` its type's variant.
[[nodiscard]] std::string_view inventory_art(const ItemInfo& info, int quality, bool identified, int row, std::string_view own, std::string_view picture);
// The ground's: `own` its unique's or set item's flippyfile, identified or not.
[[nodiscard]] std::string_view ground_art(const ItemInfo& info, std::string_view own);

}  // namespace d2d::rules
