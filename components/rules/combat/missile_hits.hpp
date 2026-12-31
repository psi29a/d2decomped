// SPDX-License-Identifier: GPL-3.0-or-later
// A missile's server hit function (Missiles.txt pSrvHitFunc) on a monster's missile: what
// it does with the unit it struck, or with none where its flight ended. The return is
// game.exe's: 0 passes the unit by, 1 ends with no damage, 2 deals the hit's damage and
// flies on, 3 deals it and ends. docs/research/re/missiles.md.
#pragma once

#include <optional>
#include <utility>
#include <vector>

namespace d2d::rules {

struct Rng;

// A spot or an offset in subtiles, {x, y}.
using SubtileOffsets = std::vector<std::pair<int, int>>;

// Do 8 (MonBlizzard's centre): a shard each `every` frames, under `radius` subtiles off it.
struct MonsterShards { int every = 3, radius = 0; };
MonsterShards monster_shards(int level, int param1, int param2, int param3);

// Do 11 (the Finger Mages' bolt): each `every` frames, `step` subtiles an axis toward a target no more than Param2 off.
struct Homing { int every = 5, step = 1; };
Homing homing(int param1, int param3);

// Do 35 (Royal Strike's chaos ice): its way turned a quarter's tangent to one side by the seed.
std::pair<int, int> swerved_way(std::pair<int, int> way, Rng& seed);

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

// Hit 43 (healing vortex): the struck unit's life (256ths) after the heal, `low` + a draw
// under `high` - `low` on the missile's seed, at most `max_life`; `overlay` when the life
// wasn't at its max (the row's ProgOverlay goes on it).
struct VortexHeal {
    int life = 0;
    bool overlay = false;
};
VortexHeal vortex_heal(int life, int max_life, int low, int high, Rng& seed);

// Hit 55 (baal inferno): a player's mana (stat 8, 256ths) after the drain, sHitPar1 percent
// (1..100) of it, at least 1, at most what's left; none when nothing is drained.
std::optional<int> inferno_mana(bool player, int mana, int hit_par1);
int inferno_return(bool player, int mana, int hit_par1);

// Hit 25 (pantherpotgreen): its ring of eight, the offsets from the start of every `stride`th
// way (stride under 1 as 1), in the order they're made.
SubtileOffsets eight_ways(int stride);

// The client's hit 9 (Holy Bolt, the Fist's bolts) on a unit: `hit` false, it passes on unheard; `heals`, the row's
// ProgOverlay goes on the unit when it has one (over 0); `puffs`, teethexplode where the bolt is. `friendly`: a pet or an
// ally the owner's skill heals. `monster` false: a player (true with no other type).
struct HolyTouch {
    bool hit = false, heals = false, puffs = false;
    friend constexpr bool operator==(const HolyTouch&, const HolyTouch&) = default;
};
HolyTouch client_holy_touch(int hit_par1, int hit_par2, bool friendly, bool monster, bool undead, bool demon);

// Hits 38 and 40 (the catapults' charged and spike balls): how many, (level - 1) x sHitPar2 +
// sHitPar1, else the missile's skill's calc4 at least 1; none when that's needed and there's
// no skill (`calc4` empty).
std::optional<int> burst_count(int level, int hit_par1, int hit_par2, std::optional<int> calc4);

// Hit 38's star: the offsets from the start of the missiles made for `count`, in order. It
// makes more than `count` (every arm ends on one), and none for a count over 40.
SubtileOffsets star_offsets(int count);

// Hits 14 and 47's fires (FUN_005aaa90, 0x6e2550 / 0x6e2598; the client's 0x6db540 / 0x6db588): their spots round it.
inline constexpr std::pair<int, int> kMeteorFires[] = { { 2, -2 }, { -2, -2 }, { 0, 2 }, { 0, 5 }, { -3, 3 }, { 0, 3 }, { 3, 3 }, { -1, 2 }, { 1, 1 },
                                                        { -1, -1 }, { 2, -1 }, { -4, -2 }, { -3, -2 }, { -1, -3 }, { 0, -4 }, { 1, -3 }, { 3, -3 }, { 4, -2 } };

// Hit 40's scatter round the target spot (and Shock Web's): the spots the missiles are sent at,
// from a unit at the start spot, `seed` that unit's (set anew from the target's x). A count
// under 2 or a radius under 2 sends one, at the target; else `count` draws, each spot kept
// only when it's 2 subtiles or more from the start.
SubtileOffsets scatter_targets(Rng& seed, std::pair<int, int> start, std::pair<int, int> target, int count, int radius);

}  // namespace d2d::rules
