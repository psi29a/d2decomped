// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act4.md.
#pragma once

#include <act4/shared.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// a4q0 (word 0x18, FUN_005b3780): Tyrael's welcome (664) and "!" till bit 0;
// hearing it sets bit 0 (LAB_005b36a0).
struct Act4Opening {
    static constexpr int kQuest = 0x18, kTyrael = act4_detail::kTyrael, kWelcome = 664;
    [[nodiscard]] static std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc);
    // 0x5b3750
    [[nodiscard]] static bool alert(const QuestBits& quest_bits, int npc) { return npc == kTyrael && !quest::bit(quest_bits, kQuest, 0); }
    static void said(QuestBits& quest_bits, int npc, int string) { if (npc == kTyrael && string == kWelcome) quest::set(quest_bits, kQuest, 0); }
};

}  // namespace d2d::rules
