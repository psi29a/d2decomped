// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of hratli.hpp's functions; their notes are in the header.
#include "hratli.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

void HratliGreeting::join(const QuestBits& quest_bits, QuestBits& game_bits) {
    if (quest::bit(quest_bits, kQuest, 0)) quest::set(game_bits, kQuest, 13);
}

auto HratliGreeting::talk(const QuestBits& quest_bits, int npc, int player_class) -> std::vector<QuestMsg> {
    if (npc != kHratli || quest::bit(quest_bits, kQuest, 0)) return {};
    return { { player_class == 1 ? kSorceress : kGreeting, true } };
}

void HratliGreeting::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string) {
    if (npc != kHratli || (string != kGreeting && string != kSorceress)) return;
    quest::set(quest_bits, kQuest, 0);
    quest::set(game_bits, kQuest, 13);
}

}  // namespace d2d::rules
