// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
// ItemStatCost op 2: a player's or monster's per-level stats onto their targets.

#include "combat.hpp"

#include <cstdint>
#include <span>

namespace d2d::rules {

// What the maxima's per-level stats add, in 256ths (as game.exe keeps them).
struct PerLevelMaxima {
    std::int64_t life = 0, mana = 0, stamina = 0;
};

// Adds each op 2 stat's (summed source x level) >> op param to its target in
// `sum`, but those onto maxhp / maxmana / maxstamina, which it returns instead.
// No effect below level 1. Not the item-local ones (214, 215, 218, 219).
PerLevelMaxima add_per_level(StatSum& sum, std::int64_t level);

// ItemStatCost's op 2 rows: the source, its op stat1, op param and the source's ValShift.
struct PerLevelRow {
    int source = 0, target = 0, shift = 0, value_shift = 0;
};
std::span<const PerLevelRow> per_level_rows();

}  // namespace d2d::rules
