// SPDX-License-Identifier: GPL-3.0-or-later
// DifficultyLevels.txt and experience.txt.
#pragma once

#include <array>
#include <cstdint>
#include <vector>

namespace d2d::game {

struct DifficultyTables {
    std::vector<std::int64_t> exp_next;          // experience.txt: exp for level+1, by level
    std::vector<int> exp_ratio;                  // experience.txt ExpRatio, by level (rules::kill_award)
    int exp_ratio_shift = 10, max_level = 99;    // the MaxLvl row's ExpRatio and Amazon
    std::array<std::int64_t, 3> resist_penalty{ 0, -40, -100 };   // DifficultyLevels.txt
    std::array<int, 3> curse_divisor{};          // DifficultyLevels AiCurseDivisor (+0x1c): Confuse / Attract / Dim Vision / Terror's length / it (FUN_005c37a0)
    std::array<int, 3> static_field_min{};       // DifficultyLevels StaticFieldMin (+0x40): no Static Field at or under this % of max life (FUN_005c9800, expansion)
    std::array<int, 3> cold_divisor{};           // DifficultyLevels MonsterColdDivisor (+0x18): a monster's chill length / it
    std::array<int, 3> life_steal_divisor{ 1, 1, 1 };   // DifficultyLevels LifeStealDivisor (+0x28): a player's life steal / it (FUN_0057c420)
    std::array<int, 3> mana_steal_divisor{ 1, 1, 1 };   // DifficultyLevels ManaStealDivisor (+0x2c)
    std::array<int, 3> freeze_divisor{};         // DifficultyLevels MonsterFreezeDivisor (+0x14): a monster's freeze length / it
    std::array<int, 3> hireling_boss_pct{ 100, 100, 100 };   // DifficultyLevels HireableBossDamagePercent (+0x38): a hireling's damage % on a MonStats boss (FUN_0057c060)
};

}  // namespace d2d::game
