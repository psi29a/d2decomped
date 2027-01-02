// SPDX-License-Identifier: GPL-3.0-or-later
// Act 4's quests (docs/research/re/quests-act4.md): the opening (a4q0),
// The Fallen Angel (a4q1, Izual), Terror's End (a4q2, the seals and
// Diablo) and The Hellforge (a4q3). One player's view of each record;
// World (world/quests/act4.cpp) runs them at its quest hooks. The log
// (+0xb) moves where the records call FUN_00544300; `news` is its flag 1,
// the log sent again to each player (FUN_005b3940 / 4e40 / 59c0: told()).
#pragma once

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

namespace act4_detail {
inline constexpr int kTyrael = 367, kCain = 246, kIzualGhost = 406, kFortress = 103, kChaosSanctuary = 108;
// FUN_0065c3e0: bits 2..11 cleared.
inline void clear_steps(QuestBits& quest_bits, int quest) { for (int bit = 2; bit <= 11; ++bit) quest::set(quest_bits, quest, bit, false); }
// FUN_005b3940 / FUN_005b4e40 / FUN_005b59c0: whether the log goes to this player's bits.
bool told(const QuestBits& quest_bits, int quest);
struct Entry { int npc, string; bool greet; };
std::vector<QuestMsg> block_for(const std::vector<Entry>& block, int npc);
}  // namespace act4_detail

}  // namespace d2d::rules
