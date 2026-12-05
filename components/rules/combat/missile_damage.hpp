// SPDX-License-Identifier: GPL-3.0-or-later
// A missile's damage function (Missiles.txt pSrvDmgFunc): what it makes of the
// hit's record before the target's resistances. docs/research/re/missiles.md.
#pragma once

#include "rules.hpp"

#include <optional>

namespace d2d::rules {

// pSrvDmgFunc's values d2d runs here (3 and 5 are the soft hit's and Blessed Hammer's).
enum class MissileDamageFunction {
    kMovePhysical = 1,      // Fire, Magic and Cold Arrow
    kFreezePercent = 2,     // Ice Arrow, Royal Strike's ice
    kFreezeLength = 4,      // Ice Blast
    kStunByLevel = 7,       // War Cry, Shock Wave
    kOverlay = 8,           // Eruption's cracks
    kStun = 9,              // Twister
    kFreezeAndChill = 10,   // Blades of Ice's cubes
    kMoveAll = 12,          // Lightning Bolt
    kKnockback = 14,        // Molten Boulder
};

// Functions 1 and 12: what of the physical (256ths) `pct` takes into the element.
int moved_physical(int physical, int pct);

// The record's freeze (+0x34) and chill (+0x30) lengths after functions 2, 4 and 10;
// any other leaves the chill alone. `cold_len`: the missile's.
struct ColdLengths { int freeze = 0, chill = 0; };
ColdLengths missile_cold_lengths(int func, int par1, int cold_len);

// Functions 7 and 9: the record's stun length; none for another.
std::optional<int> missile_stun(int func, int par1, int level, int skill_par1, int skill_par2);
inline constexpr int kMissileStunHitClass = 0x60;

// Function 14: its chance in 100 on a player or a monster of this size, and the roll on the missile's seed.
int missile_knock_chance(int par1, int par2, bool player, bool small, bool large);
bool missile_knock(int chance, Rng& missile_seed);

// A hit function's (pSrvHitFunc 13, Glacial Spike's) length on its record, by the missile's
// EType as ElemTypes.txt numbers it: cold chills, frze freezes, pois, stun and burn their own;
// another type takes none.
struct HitLengths { int chill = 0, poison = 0, stun = 0, burn = 0, freeze = 0; };
HitLengths hit_lengths(int elem_code, int length);

}  // namespace d2d::rules
