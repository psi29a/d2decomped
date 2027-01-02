// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act3.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Act 3's opening (a3q0.cpp, record 0xe, word 0x10): Hratli greets (465;
// a sorceress hears 466, FUN_005b6f20: the player's class 1) with his "!"
// (FUN_005b6fa0) till bit 0; hearing it sets bit 0 and the game's bit 13
// (LAB_005b6ed0), as a join with bit 0 does (LAB_005b6fd0).
struct HratliGreeting {
    static constexpr int kQuest = 0x10, kHratli = monster_ids::kHratli, kGreeting = 465, kSorceress = 466;
    static void join(const QuestBits& quest_bits, QuestBits& game_bits);
    [[nodiscard]] static std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player_class);
    [[nodiscard]] static bool alert(const QuestBits& quest_bits, int npc) { return npc == kHratli && !quest::bit(quest_bits, kQuest, 0); }
    static void said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string);
};

}  // namespace d2d::rules
