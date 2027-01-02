// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of opening.hpp's functions; their notes are in the header.
#include "opening.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

auto Act4Opening::talk(const QuestBits& quest_bits, int npc) -> std::vector<QuestMsg> {
    if (npc == kTyrael && !quest::bit(quest_bits, kQuest, 0)) return { { kWelcome, true } };   // 0x5b36d0
    return {};
}

}  // namespace d2d::rules
