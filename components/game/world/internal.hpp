// SPDX-License-Identifier: GPL-3.0-or-later
// What the world/ files share: no part of the game's API.
#pragma once

#include "ai/units.hpp"
#include "fight.hpp"
#include "gamedata.hpp"

#include <cstdint>
#include <functional>
#include <optional>
#include <utility>
#include <vector>

namespace d2d::game {

// `level`'s units states, the ones its rooms made since (populate) added as they start.
void grow_states(std::vector<UnitState>& states, const Level& level);

// A chest trap's fallback spot (FUN_0064e840's box path, size 0 and mask 0x3f11): the first
// {x + i, y + m} whose 2x2 box clears `mask` on the level's static grid and of `crowd`'s units,
// searching rings r = 1..49 outward (objects.cpp "Trap monsters"). None: nullopt.
std::optional<std::pair<int, int>> trap_fallback_spot(const Level& level, const Crowd& crowd, int x, int y, std::uint16_t mask);

// A blast's damage taken: life under one point after it is 0.
void take_blast(std::int64_t& life, int taken);

// A fire blast's damage and gear fire absorb (FUN_005dfa00 type 1 -> FUN_0057c1e0 -> FUN_0057c6c0):
// MDR before fire resist, % absorb (capped at 40%) and flat absorb, heal-before-damage capped at max_life.
void take_fire_blast(std::int64_t& life, std::int64_t max_life, int damage, int mdr, int fire_res, int abs_pct, int abs_flat);

// The Storm shrine's loss (FUN_00582da0, its Arg0 `pct`) on a player's life stat (256ths), on a monster or the merc.
// tools/emu/storm_shrine.py runs game.exe's.
void storm_life(std::int64_t& life, int pct);
void storm_life(Monster& unit, int pct);

// The Storm shrine's strike on a hero's side: its life stat and its merc when the hero is `on` the shrine's
// `level`, its live pets on `level`, each with life left that `about` (in the search's rooms, by its place) takes.
// tools/emu/storm_struck.py runs game.exe's search.
void storm_side(Fight::Hero& hero, const Level* hero_level, const Level* level, const std::function<bool(float, float)>& about, int pct);

}  // namespace d2d::game
