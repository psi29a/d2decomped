// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <quest.hpp>

namespace d2d::rules {

// The Search for Cain, one game's (a1q4.cpp, the record at FUN_005971b0).
// Lut Gholein's palace (a2q4.cpp): two invisible objects in the town's DS1
// place Jerhyn and the gate guard as their rooms come up. Object 121
// (InitFn 18, FUN_0059f380) makes Jerhyn there when quest 8 and 12 lack
// bit 13 and the Seven Tombs record (id 13, quest 14) is open with state
// under 2. Object 122 (InitFn 19, FUN_0059f440) makes the guard (331) one
// subtile east unless quest 14 has bit 13, and Jerhyn in the palace
// (FUN_0059ef70: x - 10 with that record open and under 2, else x + 15;
// y - 3) unless quests 8 and 9 lack bit 13 and the record holds.
// The bits are the game's flags (`game_bits`, game +0x10f4 +0xc,
// FUN_00544760); the record is the Seven Tombs' (FUN_00543640: +9 open,
// +0xc state).
struct PalaceSpots {
    bool outside = false, palace = false, guard = false;
    bool palace_west = false;          // the palace spot is x - 10 (else x + 15)
};

[[nodiscard]] PalaceSpots palace_spots(const QuestBits& game_bits, bool tombs_open, int tombs_state);

}  // namespace d2d::rules
