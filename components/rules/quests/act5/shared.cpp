// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of shared.hpp's functions; their notes are in the header.
#include "shared.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

namespace act5_detail {

bool told(const QuestBits& quest_bits, int quest) {
    return !(quest::bit(quest_bits, quest, 0) || quest::bit(quest_bits, quest, 15)) || quest::bit(quest_bits, quest, 13) || quest::bit(quest_bits, quest, 14);
}

std::vector<QuestMsg> block_for(const std::vector<Entry>& block, int npc) {
    std::vector<QuestMsg> out;
    for (const auto& entry : block) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// Each record's per-player marks of its state (LAB_00586de0 and kin): 2 →
// bit 2, 3 → bit 3 (a5q1: bit 4 with the log at 2).
void mark(QuestBits& quest_bits, int quest, int state, bool four) {
    if (quest::bit(quest_bits, quest, 0) || quest::bit(quest_bits, quest, 1)) return;
    if (state == 2) quest::set(quest_bits, quest, 2);
    if (state == 3) quest::set(quest_bits, quest, four ? 4 : 3);
}

}

}  // namespace d2d::rules
