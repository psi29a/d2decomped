// SPDX-License-Identifier: GPL-3.0-or-later
#include "layer_token.hpp"

#include <string_view>

namespace d2d::rules {

// FUN_004dad80: a crossbow is drawn in two halves, each layer the right hand's (0x4dade5); a bow leaves the right
// hand bare; state 0x65 (holyshield) with a usable shield in cell 4 or 5 (FUN_0063c8f0) swaps the shield's graphic.
LayerToken layer_token(int layer, std::string_view weapon_class, bool holy_shield, bool shield) {
    constexpr int kRight = 5, kLeft = 6, kShield = 7;
    if (weapon_class == "xbw" && (layer == kRight || layer == kLeft)) return LayerToken::right_hand;
    if (weapon_class == "bow" && layer == kRight) return LayerToken::bare;
    return layer == kShield && holy_shield && shield ? LayerToken::holy_shield : LayerToken::own;
}

}  // namespace d2d::rules
