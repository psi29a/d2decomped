// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of hadriel.hpp's functions; their notes are in the header.
#include "hadriel.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

static bool forge_ahead(const QuestBits& quest_bits) {
    return !quest::bit(quest_bits, 0x1b, 0) && !quest::bit(quest_bits, 0x1b, 1) && !quest::bit(quest_bits, 0x1b, 13);
}

// FUN_005b6940, block 0x73e5c0: kind 1, sent as a greeting (0).
auto Hadriel::talk(const QuestBits& quest_bits, int npc, bool diablo_dead) -> std::vector<QuestMsg> {
    if (npc != kNpc) return {};
    if (forge_ahead(quest_bits)) return { { kForgeUnbroken, true } };
    if (!diablo_dead) return { { kDiabloLives, true } };
    return {};
}

// FUN_005b69f0.
auto Hadriel::alert(const QuestBits& quest_bits, int npc) -> bool {
    return npc == kNpc && (forge_ahead(quest_bits) || (!quest::bit(quest_bits, 0x1a, 13) && !quest::bit(quest_bits, 0x1a, 0)));
}

}  // namespace d2d::rules
