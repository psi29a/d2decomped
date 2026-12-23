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

// A level's own name (FUN_00453e70: the automap's top line, FUN_0045a050, and
// a portal's, FUN_00454f30's object case): its Levels.txt LevelName text (row
// +0x16e), but for the Den of Evil string 0x13b8 ("Den of Evil") while its
// quest is open, as above, else 0x13b7 ("Cave Level 1"). The string id, 0 for
// the row's text.
inline constexpr int kDenOpenName = 0x13b8, kDenClosedName = 0x13b7;
[[nodiscard]] constexpr int level_title_string(int level, bool den_open) noexcept {
    if (level != level_ids::kDenOfEvil) return 0;
    return den_open ? kDenOpenName : kDenClosedName;
}

// Where it's kept (0x4553ff..0x45541f): the tile unit's screen point plus the
// middle of its LvlWarp select box {SelectX, SelectY, SelectDX, SelectDY}
// (the box FUN_00463ee0 hit-tests; the sizes shifted right, unsigned). The
// text is centred on x with its bottom at y (FUN_00502280(text, x, y, 0, 1):
// white, centred; hover_box draws it).
[[nodiscard]] constexpr std::array<int, 2> warp_label_spot(int unit_x, int unit_y, const std::array<int, 4>& select) noexcept {
    return { unit_x + select[0] + int(unsigned(select[2]) >> 1), unit_y + select[1] + int(unsigned(select[3]) >> 1) };
}

// A unit under the cursor as FUN_00467ac0 weighs it (cursor-units.md "The walk"): its type's rank (0x711f98:
// players, monsters and warps 0, a dead player 1, items -4, objects -6), its screen point's squared pixels from
// the player's (FUN_004673c0), and for an object whether it's a door (IsDoor), open, on which axis (Orientation
// 1: y) and its spot in subtiles.
inline constexpr int kObjectRank = -6;   // 0x711f98's type 2: no other type ranks -6
struct CursorUnit {
    int rank = 0;
    std::int64_t apart = 0;
    bool object = false, door = false, door_open = false, door_on_y = false;
    int sub_x = 0, sub_y = 0;
};

// Whether `candidate` takes the cursor from `best`. An object against a unit of another type goes by place
// first when it's a door (0x467c9b..: FUN_00467250, the door walked first): the door wins while open (unit
// +0x10 not 0) or while it stands strictly between the player and the other unit on its axis, and loses
// otherwise. Else the higher rank wins, and on the same rank the one strictly nearer the player on screen.
[[nodiscard]] constexpr bool cursor_prefers(const CursorUnit& candidate, const CursorUnit& best, std::array<int, 2> player_sub) noexcept {
    if (candidate.object != best.object && (candidate.object ? candidate : best).door) {
        const CursorUnit& door = candidate.object ? candidate : best;
        const CursorUnit& other = candidate.object ? best : candidate;
        const std::size_t axis = door.door_on_y ? 1 : 0;
        const int door_at = axis ? door.sub_y : door.sub_x, player = player_sub[axis], other_at = axis ? other.sub_y : other.sub_x;
        const bool door_wins = door.door_open || (player < door_at && door_at < other_at) || (other_at < door_at && door_at < player);
        // 0x467310: a closed door between, on x or on y with Orientation 1.
        return door_wins == candidate.object;
    }
    if (candidate.rank != best.rank) return candidate.rank > best.rank;
    return candidate.apart < best.apart;
}

// Whether the cursor's warp (a tile unit: rank 0, `warp_apart` from the player, at `warp_sub`) takes the cursor
// from `unit`; the unit is kept on a tie.
[[nodiscard]] constexpr bool warp_takes_cursor(const CursorUnit& unit, std::int64_t warp_apart, std::array<int, 2> warp_sub,
                                               std::array<int, 2> player_sub) noexcept {
    return cursor_prefers(CursorUnit{ .apart = warp_apart, .sub_x = warp_sub[0], .sub_y = warp_sub[1] }, unit, player_sub);
}

}  // namespace d2d::rules
