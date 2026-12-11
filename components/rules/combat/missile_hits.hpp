// SPDX-License-Identifier: GPL-3.0-or-later
// A missile's server hit function (Missiles.txt pSrvHitFunc) on a monster's missile: what
// it does with the unit it struck, or with none where its flight ended. The return is
// game.exe's: 0 passes the unit by, 1 ends with no damage, 2 deals the hit's damage and
// flies on, 3 deals it and ends. docs/research/re/missiles.md.
#pragma once

#include <optional>

namespace d2d::rules {

// Hit 1 (impfireball, vampirefireball, the arrows' blasts): the area's radius in subtiles,
// sHitPar1 when over 0, else the missile's skill's calc1 at least 1; none with no skill.
std::optional<int> area_hit_radius(int hit_par1, bool has_skill, int calc1);

// The area's record on one unit: `result_flags` (Missiles.txt ResultFlags) 0 neither rolls
// nor lands; else the unit's avoid / evade roll runs and, with none, flag 1 lands it.
bool area_hit_rolls(int result_flags);
bool area_hit_lands(int result_flags, bool defended);

// Hit 31 (firehead): the owner's life (256ths) after the leech of `rolled` (the element's
// roll, 256ths; under 0 adds nothing), at most `max_life`.
int leech_life(int life, int max_life, int rolled);
inline int leech_return(bool collide_kill) { return collide_kill ? 3 : 2; }

// Hit 55 (baal inferno): a player's mana (stat 8, 256ths) after the drain, sHitPar1 percent
// (1..100) of it, at least 1, at most what's left; none when nothing is drained.
std::optional<int> inferno_mana(bool player, int mana, int hit_par1);
int inferno_return(bool player, int mana, int hit_par1);

}  // namespace d2d::rules
