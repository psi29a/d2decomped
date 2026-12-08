// SPDX-License-Identifier: GPL-3.0-or-later
// A level warp's name under the cursor (FUN_00454f30, the unit type 5 case,
// game.exe 1.14d): cursor-units.md "The name over a unit".
#pragma once

#include <level_ids.hpp>

#include <array>
#include <cstdint>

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

// The drawn unit under the cursor as FUN_00467ac0 weighs it against the cursor's warp (cursor-units.md "The
// walk"): its type's rank (0x711f98: players and monsters 0, a dead player 1, items -4, objects -6), its screen
// point's squared pixels from the player's (FUN_004673c0), and a door's (IsDoor) mode, axis (Orientation 1:
// y) and spot in subtiles.
struct CursorUnit {
    int rank = 0;
    std::int64_t apart = 0;
    bool door = false, door_open = false, door_on_y = false;
    int sub_x = 0, sub_y = 0;
};

// Whether the warp (rank 0, `warp_apart` from the player, its tile unit at `warp_sub`) takes the cursor from
// `unit`. A higher rank wins; on the same rank the one strictly nearer the player on screen, the unit kept on
// a tie. A door is weighed by place before rank (0x467c9b..: FUN_00467250, the door walked first): it keeps
// the cursor while open (unit +0x10 not 0) or while it stands strictly between the player and the warp on its
// axis; otherwise the warp takes it.
[[nodiscard]] constexpr bool warp_takes_cursor(const CursorUnit& unit, std::int64_t warp_apart, std::array<int, 2> warp_sub,
                                               std::array<int, 2> player_sub) noexcept {
    if (unit.door) {
        if (unit.door_open) return false;
        const std::size_t axis = unit.door_on_y ? 1 : 0;
        const int door = axis ? unit.sub_y : unit.sub_x, player = player_sub[axis], warp = warp_sub[axis];
        return !((player < door && door < warp) || (warp < door && door < player));
    }
    if (unit.rank != 0) return unit.rank < 0;
    return warp_apart < unit.apart;
}

}  // namespace d2d::rules
