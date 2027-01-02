// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of betrayal.hpp's functions; their notes are in the header.
#include "betrayal.hpp"

#include <act5/shared.hpp>
#include <quest.hpp>

#include <utility>
#include <vector>

namespace d2d::rules {

const std::vector<act5_detail::Entry> BetrayalQuest::kBlocks[5] = {
    { { 512, 20137, true } },
    { { 511, 20141, false }, { 520, 20139, false }, { 513, 20140, false }, { 515, 20142, false } },
    { { 511, 20145, false }, { 520, 20144, false }, { 512, 20143, false }, { 513, 20146, false }, { 515, 20147, false } },
    { { 511, 20150, false }, { 520, 20149, false }, { 512, 20148, true }, { 513, 20151, false }, { 515, 20152, false } },
    { { 511, 20150, false }, { 520, 20149, false }, { 512, 20148, false }, { 513, 20151, false }, { 515, 20152, false } },
};

// The player joins (FUN_0058b990). Shut (+9 clear: state 5, 0x58b9a1), a
// player without level 0x7b's waypoint (Halls of Pain: FUN_00660e00, then
// FUN_00660e50 answering 0) sets data +0x89 (0x58b9de): Anya's think opens
// her portal again (FUN_0058bc80).
auto BetrayalQuest::join(const QuestBits& quest_bits, bool halls_of_pain) -> void {
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open) { state = 5; if (!halls_of_pain) portal_again = true; return; }
    if (quest::bit(quest_bits, kQuest, 1)) return;
    if (quest::bit(quest_bits, kQuest, 3)) { portal_due = true; log = 2; quest::state_to(state, 3); news = true; }
    else if (quest::bit(quest_bits, kQuest, 2)) { portal_due = true; log = 1; quest::state_to(state, 2); news = true; }
}

// A level change (LAB_0058bab0): out of Harrogath at 2 → 3; into the
// temple (121) with the log 1 → 2.
auto BetrayalQuest::enter(QuestBits& quest_bits, int from, int into) -> void {
    if (from == act5_detail::kHarrogath && state == 2) { quest::state_to(state, 3); act5_detail::mark(quest_bits, kQuest, state); }
    if (into == act5_detail::kNihlathaksTemple && log == 1) { log = 2; news = true; told_heard = false; }
}

auto BetrayalQuest::killed(QuestBits& quest_bits, bool about) -> bool {
    if (!open) return false;
    const bool prison = quest::bit(quest_bits, 0x25, 0) || quest::bit(quest_bits, 0x25, 1);
    if (about && prison && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 14)) { quest::set(quest_bits, kQuest, 1); quest::set(quest_bits, kQuest, 13); }
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 13)) quest::set(quest_bits, kQuest, 14);
    quest::state_to(state, 4);
    return !std::exchange(timer_set, true);
}

// Anya's talk closes (FUN_0058b050): the log 1 after 20137; true when her
// portal to the temple is to open (FUN_0058af90: object 60 at her spot +10,
// +5 subtiles, to level 121).
auto BetrayalQuest::talk_closed(int npc) -> bool {
    if (npc != kAnya) return false;
    if (std::exchange(told_heard, false)) { log = 1; news = true; }
    if (!portal_due || portal_made) return false;
    portal_made = true; portal_due = false;
    return true;
}

// Heard (FUN_0058b1c0): whether the chain (a5q5) opens.
auto BetrayalQuest::said(QuestBits& quest_bits, int npc, int string) -> bool {
    if (npc != kAnya) return false;
    if (string == kTold && open) { quest::state_to(state, 2); told_heard = portal_due = true; act5_detail::mark(quest_bits, kQuest, state); return false; }
    if (string != kReward) return false;
    news = true;
    quest::set(quest_bits, kQuest, 4);
    if (quest::bit(quest_bits, kQuest, 13)) { quest::state_to(state, 5); return true; }
    return false;
}

auto BetrayalQuest::talk(const QuestBits& quest_bits, int npc) const -> std::vector<QuestMsg> {
    if (!quest::bit(quest_bits, 0x25, 0) && !quest::bit(quest_bits, 0x25, 1)) return {};
    if (npc == kAnya && state == 1) return !quest::bit(quest_bits, kQuest, 1) && !quest::bit(quest_bits, kQuest, 0) ? act5_detail::block_for(kBlocks[0], npc) : std::vector<QuestMsg>{};
    if (quest::bit(quest_bits, kQuest, 1)) return act5_detail::block_for(kBlocks[quest::bit(quest_bits, kQuest, 4) ? 4 : 3], npc);
    if (quest::bit(quest_bits, kQuest, 0) || !(state < 4 || quest::bit(quest_bits, kQuest, 13)) || !open || state < 1 || state > 5) return {};
    return act5_detail::block_for(kBlocks[state - 1], npc);
}

// The "!" (FUN_0058b870).
auto BetrayalQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (npc != kAnya) return false;
    if (state == 1) return (quest::bit(quest_bits, 0x25, 0) || quest::bit(quest_bits, 0x25, 1)) && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    return quest::bit(quest_bits, kQuest, 13) && !quest::bit(quest_bits, kQuest, 4);
}

// The log (FUN_0058af00).
auto BetrayalQuest::log_state(const QuestBits& quest_bits) const -> int {
    if (quest::bit(quest_bits, kQuest, 0)) return 0;
    if (quest::bit(quest_bits, kQuest, 1) || quest::bit(quest_bits, kQuest, 13)) return quest::bit(quest_bits, kQuest, 4) ? 5 : 4;
    if (!open) return 0;
    if (quest::bit(quest_bits, kQuest, 14)) return 0xc;
    return state < 4 ? log : 0;
}

}  // namespace d2d::rules
