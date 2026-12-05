// SPDX-License-Identifier: GPL-3.0-or-later
// FUN_005adf10 (0x5ae158..0x5ae17f) calls the row's pSrvDmgFunc (table 0x73c960) on the
// record FUN_005a89a0 filled, only on the unit the missile itself struck; then
// FUN_005ad730 deals it. tools/emu/missile_dmg.py runs game.exe's own.
#include "missile_damage.hpp"

#include "points.hpp"
#include "rules.hpp"

#include <algorithm>
#include <optional>

namespace d2d::rules {

// FUN_005ad050 (1) and FUN_005ad0f0 (12): DmgCalc1 (+0x90, FUN_0064b7c0), over 0 and at most
// 100, MulDiv(physical, pct, 100), no more than the physical.
int moved_physical(int physical, int pct) {
    return pct > 0 ? std::min(mul_div(physical, std::min(pct, 100), 100), physical) : 0;
}

// FUN_005ad1b0 (2): the missile's cold length (stat 0x38) x dParam1 (negative as 0) / 100 freezes
// and none chills; FUN_005ad290 (4): the record's length freezes instead of chilling;
// FUN_005ad2b0 (10): it does both.
ColdLengths missile_cold_lengths(int func, int par1, int cold_len) {
    switch (static_cast<MissileDamageFunction>(func)) {
        case MissileDamageFunction::kFreezePercent: return { .freeze = mul_div(cold_len, std::max(par1, 0), 100) };
        case MissileDamageFunction::kFreezeLength: return { .freeze = cold_len };
        case MissileDamageFunction::kFreezeAndChill: return { .freeze = cold_len, .chill = cold_len };
        default: return { .chill = cold_len };
    }
}

// FUN_005ad3e0 (7): dParam1, or at 0 or less the skill's Param1 + (level - 1) x Param2 (FUN_004e6ca0,
// 0 below level 1); FUN_005ad4a0 (9): dParam1 or the skill's Param2. Both write hit class 0x60.
std::optional<int> missile_stun(int func, int par1, int level, int skill_par1, int skill_par2) {
    switch (static_cast<MissileDamageFunction>(func)) {
        case MissileDamageFunction::kStunByLevel: return par1 > 0 ? par1 : level > 0 ? skill_par1 + (level - 1) * skill_par2 : 0;
        case MissileDamageFunction::kStun: return par1 > 0 ? par1 : skill_par2;
        default: return std::nullopt;
    }
}

// FUN_005a8f20 (EDX the missile, stack the record and the length; FUN_005aa8b0 calls it only for a
// length over 0, 0x5aaa27): the missile row's EType byte (+0xe4, FUN_0064b0c0, the low byte alone)
// picks the record field: 4 cold +0x30, 5 pois +0x2c, 9 stun +0x44, 11 burn +0x18, 12 frze +0x34.
// tools/emu/hit_lengths.py runs it against game.exe (tests/test_hit_lengths.cpp).
HitLengths hit_lengths(int elem_code, int length) {
    switch (elem_code & 0xff) {
        case 4: return { .chill = length };
        case 5: return { .poison = length };
        case 9: return { .stun = length };
        case 11: return { .burn = length };
        case 12: return { .freeze = length };
        default: return {};
    }
}

// FUN_005ad630 (14): dParam2, on a player with dParam1 1 or more; on a monster by MonStats2 small
// (flag 10) and large (11): dParam1 0 small ones only, 1 twice on a small and never on a large,
// 2 or more three times on a small and twice on one neither.
int missile_knock_chance(int par1, int par2, bool player, bool small, bool large) {
    if (player) return par1 >= 1 ? par2 : 0;
    if (par1 < 1) return small ? par2 : 0;
    if (par1 == 1) return small ? par2 * 2 : large ? 0 : par2;
    return small ? par2 * 3 : large ? par2 : par2 * 2;
}

// A draw only with a chance over 0: FUN_0045c390(missile +0x20, 100) below it sets result flag 8.
bool missile_knock(int chance, Rng& missile_seed) { return chance > 0 && missile_seed(100) < chance; }

}  // namespace d2d::rules
