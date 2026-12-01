// SPDX-License-Identifier: GPL-3.0-or-later
// What the world/ files share: no part of the game's API.
#pragma once

#include "ai/units.hpp"
#include "gamedata.hpp"

#include <cstdint>
#include <vector>

namespace d2d::game {

// `level`'s units states, the ones its rooms made since (populate) added as they start.
void grow_states(std::vector<UnitState>& states, const Level& level);

// A blast's damage taken: life under one point after it is 0.
void take_blast(std::int64_t& life, int taken);

}  // namespace d2d::game
