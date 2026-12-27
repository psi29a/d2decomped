// SPDX-License-Identifier: GPL-3.0-or-later
#include "layer_effect.hpp"

namespace d2d::rules {

// FUN_004db360's first tests. A monster's fade over 15 (MonProp's irongolem row, which no 1.14d MonStats row names) shows only with an ethereal item on
// it, and without one its layers' items aren't asked.
int fade_effect(bool player, int fade, bool ethereal) {
    constexpr int kHalf = 1, kMostPlain = 15;
    if (player) return fade != 0 ? kHalf : kNoEffect;
    if (fade <= 0) return kNoEffect;
    return fade <= kMostPlain || ethereal ? kHalf : kCofEffect;
}

// Its last: the items FUN_0063c050 names for 5, 6 and 7, flag 0x400000.
int ethereal_effect(int layer) {
    return layer == 5 || layer == 6 ? 1 : layer == 7 ? 2 : kNoEffect;
}

int layer_effect(int unit, int layer) {
    if (unit == kCofEffect) return kNoEffect;
    return unit != kNoEffect ? unit : layer;
}

}  // namespace d2d::rules
