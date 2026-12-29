// SPDX-License-Identifier: GPL-3.0-or-later
// What a player's hand and shield layers show (FUN_004dad80).
// docs/research/re/compcode.md "The hands and shield as drawn"; checked by
// tools/emu/layer_token.py.
#pragma once

#include <string_view>

namespace d2d::rules {

enum class LayerToken {
    own,           // its own item's graphic, nothing without a usable one
    bare,          // "lit": nothing on a hand
    right_hand,    // the right hand's item's
    holy_shield,   // kHolyShield's
};
inline constexpr std::string_view kHolyShield = "hsh";

// `layer` 5 right hand, 6 left hand, 7 shield (0..15); `weapon_class` the unit's (unit_weapon_class).
[[nodiscard]] LayerToken layer_token(int layer, std::string_view weapon_class, bool holy_shield, bool shield);

}  // namespace d2d::rules
