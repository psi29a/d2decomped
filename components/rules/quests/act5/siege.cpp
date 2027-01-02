// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of siege.hpp's functions; their notes are in the header.
#include "siege.hpp"

#include <act5/shared.hpp>
#include <quest.hpp>

#include <utility>
#include <vector>

namespace d2d::rules {

const std::vector<act5_detail::Entry> SiegeQuest::kBlocks[5] = {
    { { 511, 20077, true } },
    { { 511, 20078, false }, { 520, 20079, false }, { 512, 20080, false }, { 513, 20081, false }, { 514, 20082, false }, { 515, 20083, false } },
    { { 511, 20084, false }, { 520, 20085, false }, { 512, 20086, false }, { 513, 20087, false }, { 514, 20088, false }, { 515, 20089, false } },
    { { 511, 20090, true }, { 520, 20091, false }, { 512, 20092, false }, { 513, 20093, false }, { 514, 20094, false }, { 515, 20095, false } },
    { { 511, 20090, false }, { 520, 20091, false }, { 512, 20092, false }, { 513, 20093, false }, { 514, 20094, false }, { 515, 20095, false } },
};

// The player joins (FUN_005875f0).
auto SiegeQuest::join(const QuestBits& quest_bits, bool malah_heard) -> void {
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open || quest::bit(quest_bits, kQuest, 1)) { log = 5; return; }
    if (quest::bit(quest_bits, kQuest, 4)) { log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { log = 1; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 2)) { log = 1; state = 2; }
    else if (malah_heard && state == 0) state = 1;
}

// Larzuk's talk closes (FUN_00586d80): log 1 after 20077, 4 after 20090.
auto SiegeQuest::talk_closed(int npc) -> void {
    if (npc != kLarzuk) return;
    if (std::exchange(told_heard, false)) { log = 1; news = true; }
    if (std::exchange(reward_heard, false)) { log = 4; news = true; }
}

// A level change (FUN_005873e0): into the barricades (110..112) at 1 / 2
// → 3; out of Harrogath at 2 → 3 (the log 1 if 0).
auto SiegeQuest::enter(QuestBits& quest_bits, int from, int into) -> bool {
    if (into >= act5_detail::kBloodyFoothills && into <= act5_detail::kArreatPlateau) {
        if (open && (state == 1 || state == 2)) {
            quest::state_to(state, 3);
            act5_detail::mark(quest_bits, kQuest, state, log == 2);
            return true;
        }
    } else if (from == act5_detail::kHarrogath && state == 2 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) {
        quest::state_to(state, 3);
        if (log == 0) { log = 1; news = true; }
        act5_detail::mark(quest_bits, kQuest, state, log == 2);
        return true;
    }
    return false;
}

// Shenk died (FUN_00587330): about him (his room or one near it) bits 1
// and 13, else 14; the log 3 if under.
auto SiegeQuest::killed(QuestBits& quest_bits, bool about) -> void {
    if (!open) return;
    // 0x587100
    if (about && !quest::bit(quest_bits, kQuest, 0)) { quest::set(quest_bits, kQuest, 1); quest::set(quest_bits, kQuest, 13); }
    else if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 13)) quest::set(quest_bits, kQuest, 14);
    if (log < 3) { log = 3; news = true; }
}

// Heard (FUN_00586e70): whether the chain (a5q2) opens.
auto SiegeQuest::said(QuestBits& quest_bits, int npc, int string) -> bool {
    if (npc != kLarzuk) return false;
    if (string == kTold) { told_heard = true; quest::state_to(state, 2); act5_detail::mark(quest_bits, kQuest, state, log == 2); return false; }
    if (string != kReward || !quest::bit(quest_bits, kQuest, 1)) return false;
    reward_heard = true;
    act5_detail::clear_steps(quest_bits, kQuest);
    quest::set(quest_bits, kQuest, 5);
    if (quest::bit(quest_bits, kQuest, 13) && state != 5) { quest::state_to(state, 5); log = 13; news = true; return true; }
    return false;
}

// The "!" (FUN_005874e0).
auto SiegeQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (npc != kLarzuk) return false;
    if (quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 5)) return true;
    return open && state == 1 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
}

// The log (FUN_00586ce0).
auto SiegeQuest::log_state(const QuestBits& quest_bits) const -> int {
    if (quest::bit(quest_bits, kQuest, 1) || quest::bit(quest_bits, kQuest, 13)) return quest::bit(quest_bits, kQuest, 5) ? 4 : 3;
    if (!open || quest::bit(quest_bits, kQuest, 0)) return 0;
    if (quest::bit(quest_bits, kQuest, 14)) return 0xc;
    return state > 4 ? 0 : log;
}

auto SiegeQuest::talk(const QuestBits& quest_bits, int npc) const -> std::vector<QuestMsg> {
    if (quest::bit(quest_bits, kQuest, 1)) return quest::bit(quest_bits, kQuest, 5) ? std::vector<QuestMsg>{} : act5_detail::block_for(kBlocks[3], npc);
    if (quest::bit(quest_bits, kQuest, 0) || !(state < 4 || quest::bit(quest_bits, kQuest, 13)) || !open || state < 1 || state > 5) return {};
    return act5_detail::block_for(kBlocks[state - 1], npc);
}

}  // namespace d2d::rules
