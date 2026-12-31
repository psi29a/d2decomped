// SPDX-License-Identifier: GPL-3.0-or-later
// What only a client shows of a player's state or channel, a client frame at a time.
#pragma once

#include "ai/units.hpp"
#include "monster_shows.hpp"

#include <rules.hpp>
#include <skills.hpp>

#include <span>
#include <string_view>

namespace d2d::game {

// The unit a state is on, its skill's level and its client seed.
struct ShownUnit {
    float x = 0, y = 0;         // cells
    int level = 1;
    d2d::rules::Rng& seed;
};
struct Sparkles { int every = 0, spread = 0, rise = 0; };   // cltcalc1..3: frames, subtiles, pixels
// Shiver Armor's ice, on its state's frame `count`.
void shiver_sparkle(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit, const Sparkles& how, int count);
// Blaze's fire where the unit walks: null, no such row.
Missile* blaze_fire(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit);
// A druid's vine: the pod it shows as, laid behind it as it goes and under it as it stands.
struct VineStep {
    std::string_view mode;
    int facing = 0;             // 0..63
    int apart = 0;              // cltcalc2: subtiles, or frames, to the next
};
void vine_trail(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit, const VineStep& step, Monster::VineTrail& trail, std::span<Missile> flying);
// Blade Fury's client frame: the blade it throws, or null while its count runs down.
Missile* blade_throw(const SightLayer& sights, const d2d::rules::Skill& skill, const ShownUnit& unit, int off_x, int off_y, int every, int& count);

}  // namespace d2d::game
