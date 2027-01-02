// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of opening.hpp's functions; their notes are in the header.
#include "opening.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

auto ActTwoOpening::talk(const QuestBits& quest_bits, int npc, int player, quest::Players& cain_missed) const -> std::vector<QuestMsg> {
    if (npc == kJerhyn && !quest::bit(quest_bits, kQuest, 0)) return { { kGreeting, true } };
    if (npc == kCain && quest::bit(quest_bits, 4, 14) && !told.has(player)) {
        cain_missed.remove(player);
        return { { kRescuedByRogues, true } };
    }
    return {};
}

auto ActTwoOpening::said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, int player) -> void {
    if (npc == kCain && string == kRescuedByRogues) told.add(player);
    if (npc != kJerhyn || string != kGreeting) return;
    quest::set(quest_bits, kQuest, 0);
    quest::set(game_bits, kQuest, 13);
}

void ActTwoOpening::join(const QuestBits& quest_bits, QuestBits& game_bits) {
    if (quest::bit(quest_bits, kQuest, 0)) quest::set(game_bits, kQuest, 13);
}

}  // namespace d2d::rules
