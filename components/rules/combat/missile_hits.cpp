// SPDX-License-Identifier: GPL-3.0-or-later
// The server hit functions a monster's missile runs (table 0x73c840). tools/emu/monster_hits.py
// runs game.exe's own; tests/game/test_monster_missile_hits.cpp holds d2d to it.
#include "missile_hits.hpp"

#include "points.hpp"

#include <algorithm>
#include <optional>

namespace d2d::rules {

// FUN_005a9a70: sHitPar1 (+0x4c) over 0 is the radius with no skill read (0x5a9ad6); else the
// missile's skill (FUN_0064a280) out of the table ends it with no walk (0x5a9ae8 / 0x5a9afa), and
// its calc1 (skill +0x138, FUN_00646ca0) is the radius, at least 1 (0x5a9b28).
std::optional<int> area_hit_radius(int hit_par1, bool has_skill, int calc1) {
    if (hit_par1 > 0) return hit_par1;
    if (!has_skill) return std::nullopt;
    return std::max(calc1, 1);
}

// The walk's sink, FUN_0056ba90 -> FUN_0056b9c0: the record's word +4 is ResultFlags OR-ed in
// (0x5a9bc3; FUN_005a8c70 adds 0x2000 to a physical roll alone), and 0 returns before the rolls
// (0x56b9f4). FUN_0057dfb0's roll (the missile's, can-block 0) clears flag 1 on any result
// (0x56ba3d); with it still set FUN_0057c6c0 deals the record (0x56ba73).
bool area_hit_rolls(int result_flags) { return (result_flags & 0xffff) != 0; }

bool area_hit_lands(int result_flags, bool defended) { return area_hit_rolls(result_flags) && !defended && (result_flags & 1) != 0; }

// FUN_005abd70: life (stat 6) + the roll when it's 0 or more (0x5abdd0's mask), no more than the
// max (FUN_00625d10), written whatever it came to (FUN_00627260).
int leech_life(int life, int max_life, int rolled) { return std::min(life + std::max(rolled, 0), max_life); }

// FUN_005acb60: a player (type 0) only; sHitPar1 1..100 (0x5acbd5..0x5acbee) of the mana through
// FUN_00483360, at least 1, all of it when that's as much or more (0x5acc0a).
std::optional<int> inferno_mana(bool player, int mana, int hit_par1) {
    if (!player || hit_par1 <= 0 || mana <= 0) return std::nullopt;
    const int pct = std::clamp(hit_par1, 1, 100);
    const int drained = std::min(std::max(mul_div(mana, pct, 100), 1), mana);
    return mana - drained;
}

// Not a player: 2 (its damage, on); a player with no sHitPar1 or no mana: 1 (none, it ends); else 2.
int inferno_return(bool player, int mana, int hit_par1) {
    if (!player) return 2;
    return hit_par1 <= 0 || mana <= 0 ? 1 : 2;
}

}  // namespace d2d::rules
