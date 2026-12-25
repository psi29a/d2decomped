// SPDX-License-Identifier: GPL-3.0-or-later
// What each kind of skill on a pad prefers to hit, in tiles a foe counts as nearer than it is
// (pad::Candidate::bonus). d2d's own: game.exe hits what its cursor is on.
#pragma once

#include <algorithm>

namespace d2d::client::pad {

// kPlain: a swing, an arrow, a bolt. kArea: lands on a spot or jumps on. kCurse: an area that marks its foes.
enum class SkillRule { kPlain, kArea, kCurse };

struct FoeFacts {
    bool boss = false, champion = false;   // a unique or an act's boss; a champion
    bool immune = false;                   // to the element that is all the skill does
    bool cursed = false;                   // this very curse is on it
    int  beside = 0;                       // the foes a few tiles round it
};

inline constexpr float kBesideReach = 3.f;        // tiles: who a foe counts as beside it
inline constexpr float kAimReach = 14.f;          // tiles: how far a pad aims, and looks for a clear line

[[nodiscard]] constexpr float foe_bonus(SkillRule rule, const FoeFacts& foe) {
    float bonus = foe.boss ? 5.f : foe.champion ? 3.f : 0.f;
    if (rule != SkillRule::kPlain) bonus += float(std::min(foe.beside, 4));
    if (rule == SkillRule::kCurse && foe.cursed) bonus -= 8.f;
    if (foe.immune) bonus -= 10.f;
    return bonus;
}

// A corpse to blow up: the one with the most living foes round it, the locked one's first.
[[nodiscard]] constexpr float corpse_bonus(int beside, bool beside_locked) {
    return float(std::min(beside, 5)) * 2.f + (beside_locked ? 12.f : 0.f);
}

}  // namespace d2d::client::pad
