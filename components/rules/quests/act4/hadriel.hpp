// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act4.md.
#pragma once

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Hadriel on the bridge to the Sanctuary (malachai, record 0x1d, FUN_005b6a70): nothing is kept of what he
// has said (0x5b69e0).
struct Hadriel {
    static constexpr int kNpc = 408, kForgeUnbroken = 668, kDiabloLives = 669;
    static std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool diablo_dead);
    static bool alert(const QuestBits& quest_bits, int npc);
};

}  // namespace d2d::rules
