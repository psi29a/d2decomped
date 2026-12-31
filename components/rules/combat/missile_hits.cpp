// SPDX-License-Identifier: GPL-3.0-or-later
// The server hit functions a monster's missile runs (table 0x73c840). tools/emu/monster_hits.py
// runs game.exe's own; tests/game/test_monster_missile_hits.cpp holds d2d to it.
#include "missile_hits.hpp"

#include "points.hpp"
#include "rules.hpp"

#include <algorithm>
#include <cstdint>
#include <optional>
#include <utility>

namespace d2d::rules {

// FUN_005ae8a0 (tools/emu/missile_frame_shard_thunk.py).
MonsterShards monster_shards(int level, int param1, int param2, int param3) {
    const int levels = level / std::max(param3, 1);
    return { .every = std::max(param2 - levels, 3), .radius = param1 + std::max(levels, 2) };
}

// FUN_005aeb60 (tools/emu/strike_approach_gate.py).
Homing homing(int param1, int param3) { return { .every = param1 < 1 ? 5 : param1, .step = std::max(param3, 1) }; }

// FUN_005b0640 (tools/emu/missile_goal_step.py): a quarter of (4x -+ y, 4y +- x), cut toward 0, never 0.
std::pair<int, int> swerved_way(std::pair<int, int> way, Rng& seed) {
    const auto [way_x, way_y] = way;
    const int side = (seed.next() & 1) != 0 ? -1 : 1;
    const int turned_x = (way_x * 4 + side * way_y) / 4, turned_y = (way_y * 4 - side * way_x) / 4;
    return { turned_x == 0 ? 1 : turned_x, turned_y == 0 ? 1 : turned_y };
}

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

// FUN_005ac350: `low` / `high` are FUN_00647bc0 / FUN_00647d00 of the missile's skill and level
// (0x5ac3ee, 0x5ac407). The draw comes first, on the missile's seed (+0x20, FUN_0045c3e0 at
// 0x5ac413), before the life is read (0x5ac424): a unit at its max still steps the seed. The
// overlay when life and max (FUN_00625d10) differ (0x5ac433); the sum capped at the max
// (0x5ac454) and written (FUN_00627260, 0x5ac463).
VortexHeal vortex_heal(int life, int max_life, int low, int high, Rng& seed) {
    const int drawn = seed(high - low) + low;
    return { std::min(life + drawn, max_life), life != max_life };
}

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

namespace {

// FUN_005ab700's tables: x at 0x6e2618, y at 0x6e25f8 (params [7] / [8], flag 2: from the start).
constexpr int kEightX[] = { 0, 2, 2, 2, 0, -2, -2, -2 };
constexpr int kEightY[] = { 2, 2, 0, -2, -2, -2, 0, 2 };

// FUN_0056d4e0's tables: the pairs' magnitudes (0x6e14f4 / 0x6e14c8) and signs (0x6e1510 /
// 0x6e14e4), and each arm's last missile (0x6e14a8 / 0x6e1488).
constexpr int kStarFar[] = { 18, 20, 17, 20, 15, 19, 18 };
constexpr int kStarNear[] = { 8, 2, 11, 4, 13, 6, 9 };
constexpr int kStarSignX[] = { -1, 1, 1, -1 };
constexpr int kStarSignY[] = { -1, -1, 1, 1 };
constexpr int kStarLastX[] = { 20, -20, 0, 0, 14, -14, -14 };
constexpr int kStarLastY[] = { 0, 0, 20, -20, 14, 14, -14 };

}  // namespace

// FUN_005ab700 (from FUN_005ab820, stride sHitPar1 at least 1): FUN_0059fa30 for entry 0 and
// every stride'th on while the byte offset is under 0x20 (tools/emu/missmode.py 5ab700).
SubtileOffsets eight_ways(int stride) {
    SubtileOffsets ways;
    const int step = std::max(stride, 1);
    for (int way = 0; way < 8; way += step) ways.emplace_back(kEightX[way], kEightY[way]);
    return ways;
}

// FUN_005ac0a0 / FUN_005ac250: (level - 1) x sHitPar2 (+0x50) + sHitPar1 (+0x4c) under 1 takes
// the skill's calc4 (+0x144, FUN_00646ca0), at least 1; a skill out of the table returns 1, no
// missile (tools/emu/missmode.py 5ac0a0 / 5ac250).
std::optional<int> burst_count(int level, int hit_par1, int hit_par2, std::optional<int> calc4) {
    const int count = (level - 1) * hit_par2 + hit_par1;
    if (count >= 1) return count;
    if (!calc4) return std::nullopt;
    return std::max(*calc4, 1);
}

// FUN_0056d4e0: (count - 1) / 5 over 7 halts on the internal error (line 0xf0d, 0x56d50c); then
// (14, -14) first, and a budget of count - 1. Seven arms run while it isn't exactly 0: pairs while
// it's over 0 (four at most, each the two factors and then them swapped, costing 2), then the
// arm's last one whatever the budget (costing 1). tools/emu/missile_star_burst.py
// (tests/star_burst_cases.inc).
SubtileOffsets star_offsets(int count) {
    SubtileOffsets made;
    if ((count - 1) / 5 > 7) return made;
    made.emplace_back(14, -14);
    int budget = count - 1;
    for (int arm = 0; arm < 7 && budget != 0; ++arm) {
        for (int quarter = 0; quarter < 4 && budget > 0; ++quarter, budget -= 2) {
            made.emplace_back(kStarSignX[quarter] * kStarFar[arm], kStarSignY[quarter] * kStarNear[arm]);
            made.emplace_back(kStarSignX[quarter] * kStarNear[arm], kStarSignY[quarter] * kStarFar[arm]);
        }
        made.emplace_back(kStarLastX[arm], kStarLastY[arm]);
        --budget;
    }
    return made;
}

// FUN_005d5bf0 (ECX game, EDX the unit; stack owner, row, count, radius, skill, level): the target
// is the unit's target unit's spot, else its path's target point (FUN_0056d2c0); the unit's seed
// (+0x20) set to {target x, 666} (FUN_00650e40, 0x5d5c21). A count of 1 or less or a radius under 2
// (0x5d5c4b / 0x5d5c67) sends one at the target (0x5d5d44); else each of `count` takes x then y as
// rand(2 x radius) + target - radius (0x5d5c89 / 0x5d5ca0) and is sent when its squared distance
// from the unit is 4 or more (FUN_006492a0, 0x5d5d1c).
SubtileOffsets scatter_targets(Rng& seed, std::pair<int, int> start, std::pair<int, int> target, int count, int radius) {
    seed = Rng{ std::uint32_t(target.first) };
    SubtileOffsets sent;
    if (count <= 1 || radius < 2) {
        sent.push_back(target);
        return sent;
    }
    for (int draw = 0; draw < count; ++draw) {
        const int spot_x = seed(2 * radius) + target.first - radius;
        const int spot_y = seed(2 * radius) + target.second - radius;
        const int apart_x = spot_x - start.first, apart_y = spot_y - start.second;
        if (apart_x * apart_x + apart_y * apart_y >= 4) sent.emplace_back(spot_x, spot_y);
    }
    return sent;
}

// FUN_004cf3c0. CltHitPar1 (+0x6c) set, a unit of FUN_00464ec0's (TargetPet) or FUN_00464f70's (TargetAlly) takes the
// overlay (+0x36, FUN_00470390) and nothing more. Else a monster must be undead (FUN_0063e990), a demon (FUN_0063e940) with
// CltHitPar2 (+0x70) 2, and a player is hit only with CltHitPar2 0. The puff is row 204 whatever CltHitSubMissile1 (+0x2c)
// says, so long as it names one. tools/emu/holy_bolt_hit.py.
HolyTouch client_holy_touch(int hit_par1, int hit_par2, bool friendly, bool monster, bool undead, bool demon) {
    if (hit_par1 != 0 && friendly) return { .hit = true, .heals = true };
    const bool takes = !monster ? hit_par2 == 0 : hit_par2 == 2 ? demon : undead;
    return { .hit = takes, .puffs = takes };
}

}  // namespace d2d::rules
