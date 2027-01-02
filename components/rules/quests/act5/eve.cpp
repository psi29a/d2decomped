// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of eve.hpp's functions; their notes are in the header.
#include "eve.hpp"

#include <act5/shared.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<act5_detail::Entry> EveQuest::kBlocks[6] = {
    { { 511, 20171, false }, { 520, 20170, false }, { 513, 20172, false }, { 515, 20174, false }, { 512, 20173, false } },
    { { 511, 20178, true }, { 520, 20177, true }, { 513, 20179, true }, { 521, 20175, true }, { 515, 20180, true }, { 512, 20176, true } },
    { { 511, 20178, true }, { 513, 20179, true }, { 521, 20175, true }, { 515, 20180, true }, { 512, 20176, true } },
    { { 511, 20178, false }, { 513, 20179, false }, { 521, 20175, false }, { 515, 20180, false }, { 512, 20176, false } },
    { { 520, 20177, true } },
    { { 520, 20177, false } },
};

// The player joins (FUN_0058e430): done, bit 10 and the next difficulty.
auto EveQuest::join(QuestBits& quest_bits) -> bool {
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open) { quest::set(quest_bits, kQuest, 10); return true; }
    if (quest::bit(quest_bits, kQuest, 1)) return false;
    if (quest::bit(quest_bits, kQuest, 3) || quest::bit(quest_bits, kQuest, 2)) {
        if (!quest::bit(quest_bits, kQuest, 3)) told = true;
        log = 1; state = 3;
    }
    return false;
}

// a5q5's chain (LAB_0058e390).
auto EveQuest::opened(QuestBits& quest_bits, bool in_act5) -> void {
    if (!open || state != 0) return;
    told = true; state = 2; log = 1; news = true;
    mark(quest_bits, in_act5);
}

// A level change (FUN_0058e190).
auto EveQuest::enter(QuestBits& quest_bits, int from, int into) -> void {
    if (from == act5_detail::kHarrogath && state == 2 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) {
        quest::state_to(state, 3);
        if (log != 1) { log = 1; news = true; }
        mark(quest_bits, true);
    }
    if (into > 0x82) {
        if (open && log < 2) { log = 2; news = true; }
        mark(quest_bits, true);
    }
}

auto EveQuest::reward(QuestBits& quest_bits, bool in_chamber) -> bool {
    if (quest::bit(quest_bits, kQuest, 0)) return false;
    if (in_chamber && !quest::bit(quest_bits, kQuest, 1)) { quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 0); return true; }
    quest::set(quest_bits, kQuest, 14);
    return false;
}

// Heard (LAB_0058d940): the town's congratulations.
auto EveQuest::said(QuestBits& quest_bits, int npc, int string) -> void {
    for (const auto& congrats : kCongrats) if (npc == congrats.npc && string == congrats.string) quest::set(quest_bits, kQuest, congrats.bit);
}

auto EveQuest::talk(const QuestBits& quest_bits, int npc) const -> std::vector<QuestMsg> {
    if (!quest::bit(quest_bits, kQuest, 0)) return state == 3 ? act5_detail::block_for(kBlocks[0], npc) : std::vector<QuestMsg>{};
    const bool here = quest::bit(quest_bits, kQuest, 13);
    const auto by_bit = [&](int bit) -> std::vector<QuestMsg> { return !quest::bit(quest_bits, kQuest, bit) ? act5_detail::block_for(kBlocks[2], npc) : here ? act5_detail::block_for(kBlocks[3], npc) : std::vector<QuestMsg>{}; };
    switch (npc) {
    case 511: return by_bit(4);
    case 512: return quest::bit(quest_bits, kQuest, 9) ? (here ? act5_detail::block_for(kBlocks[3], npc) : std::vector<QuestMsg>{}) : act5_detail::block_for(kBlocks[2], npc);
    case 513: return by_bit(6);
    case 515: return by_bit(8);
    case 520:
        if (quest::bit(quest_bits, kQuest, 10)) return {};
        if (!quest::bit(quest_bits, kQuest, 5)) return act5_detail::block_for(kBlocks[4], npc);
        return here ? act5_detail::block_for(kBlocks[5], npc) : std::vector<QuestMsg>{};
    case kTyrael: return here ? act5_detail::block_for(kBlocks[2], npc) : std::vector<QuestMsg>{};
    default: return {};
    }
}

// The "!" (FUN_0058e2b0): once done, each who's yet to say theirs.
auto EveQuest::alert(const QuestBits& quest_bits, int npc) -> bool {
    if (!quest::bit(quest_bits, kQuest, 0)) return false;
    switch (npc) {
    case 511: return !quest::bit(quest_bits, kQuest, 4);
    case 512: return !quest::bit(quest_bits, kQuest, 9);
    case 513: return !quest::bit(quest_bits, kQuest, 6);
    case 515: return !quest::bit(quest_bits, kQuest, 8);
    case 520: return !quest::bit(quest_bits, kQuest, 10) && !quest::bit(quest_bits, kQuest, 5);
    case kTyrael: return !quest::bit(quest_bits, kQuest, 7);
    default: return false;
    }
}

void EveQuest::mark(QuestBits& quest_bits, bool in_act5) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1) || !in_act5) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, 3);
}

}  // namespace d2d::rules
