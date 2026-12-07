// SPDX-License-Identifier: GPL-3.0-or-later
// A level warp's name under the cursor (FUN_00454f30, the unit type 5 case,
// game.exe 1.14d): cursor-units.md "The name over a unit".
#pragma once

#include <level_ids.hpp>

#include <array>

namespace d2d::rules {

// None when the player is more than this from the warp's tile unit
// (0x454f55..0x454f6b: FUN_006416d0 of the unit and the local player over
// 0x64, a signed compare; unit_range with a tile's size 0 and the player's 2).
inline constexpr int kWarpLabelRange = 100;

// Its text (0x455444..0x45545b): the destination's Levels.txt LevelWarp (its
// row +0x1be), but for the Den of Evil string 0x13de ("To The Den of Evil")
// while the Den's quest is open in this game (FUN_004b92e0(0, 1): S->C 0x5e's
// byte), else 0x13dd ("To The Cave Level 1"). The string id, 0 for LevelWarp.
inline constexpr int kDenOpenText = 0x13de, kDenClosedText = 0x13dd;
[[nodiscard]] constexpr int warp_label_string(int destination, bool den_open) noexcept {
    if (destination != level_ids::kDenOfEvil) return 0;
    return den_open ? kDenOpenText : kDenClosedText;
}

// Where it's kept (0x4553ff..0x45541f): the tile unit's screen point plus the
// middle of its LvlWarp select box {SelectX, SelectY, SelectDX, SelectDY}
// (the box FUN_00463ee0 hit-tests; the sizes shifted right, unsigned). The
// text is centred on x with its bottom at y (FUN_00502280(text, x, y, 0, 1):
// white, centred; hover_box draws it).
[[nodiscard]] constexpr std::array<int, 2> warp_label_spot(int unit_x, int unit_y, const std::array<int, 4>& select) noexcept {
    return { unit_x + select[0] + int(unsigned(select[2]) >> 1), unit_y + select[1] + int(unsigned(select[3]) >> 1) };
}

}  // namespace d2d::rules
