// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of terror.hpp's functions; their notes are in the header.
#include "terror.hpp"

#include <act4/shared.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <cstddef>
#include <vector>

namespace d2d::rules {

const std::vector<act4_detail::Entry> TerrorQuest::kBlocks[6] = {
    { { 367, 681, true } },
    { { 367, 683, false }, { 246, 682, false } },
    { { 367, 684, true }, { 246, 685, true } },
    { { 367, 684, false }, { 246, 685, false } },
    { { 367, 20000, true }, { 246, 20001, true } },
    { { 367, 20000, false }, { 246, 20001, false } },
};

// The player joins (FUN_005b5080).
auto TerrorQuest::join(QuestBits& quest_bits, bool expansion) -> void {
    join_more(quest_bits, expansion);
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open) return;
    if (quest::bit(quest_bits, kQuest, 4)) { log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

auto TerrorQuest::enter(QuestBits& quest_bits, int into) -> void {           // LAB_005b4ea0
    if (into == act4_detail::kFortress && state == 2 && !quest::bit(quest_bits, kQuest, 0)) {
        quest::state_to(state, 3);
        if (log < 1) log = 1;
        mark(quest_bits);
    }
    if (into == act4_detail::kChaosSanctuary && open) {
        if (state < 3) quest::state_to(state, 3);
        if (log < 1) { log = 1; news = true; }
        mark(quest_bits);
    }
}

// A seal opened (FUN_005b5630; 392..396): whether all five are open
// and the three bosses dead (the release, FUN_005b5230, once).
auto TerrorQuest::seal(int object_id) -> bool {
    if (object_id >= 392 && object_id <= 396) seals[std::size_t(object_id - 392)] = true;
    return ready();
}

// A quest-clock step. True: the timer runs (every kReleaseTicks + 1
// steps) with its count past 9, so Diablo comes now if he can; if he
// can't, it runs again (returns 0) and tries on its next run.
auto TerrorQuest::release_step() -> bool {
    if (!armed || ++release_steps < quest_timer_steps(kReleaseTicks)) return false;
    release_steps = 0;
    return ++release_runs >= kReleaseRuns;
}

// Diablo died (FUN_005b52e0 class 0xf3 -> FUN_005b4d20 for the player),
// nothing for them with the record shut.
auto TerrorQuest::diablo_died(QuestBits& quest_bits, bool expansion, int player) -> void {
    dead = true;
    if (!open) return;
    log = 13; news = true;
    if (quest::bit(quest_bits, kQuest, 0)) return;
    quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 0);
    act4_detail::clear_steps(quest_bits, kQuest);
    if (!expansion) { quest::set(quest_bits, kQuest, 6); quest::set(quest_bits, kQuest, 7); }
    rewarded.add(player);
}

auto TerrorQuest::said(QuestBits& quest_bits, int npc, int string, bool expansion) -> Heard {   // FUN_005b4670
    Heard out;
    if (npc == kTyrael && string == kTold) { quest::state_to(state, 2); heard = true; mark(quest_bits); }
    if (npc == kTyrael && string == kTyraelLast) quest::set(quest_bits, kQuest, 7, false);
    if (npc == kTyrael && string == kTyraelPortal && expansion) {
        quest::set(quest_bits, kQuest, 9);
        if (!portal_made) { portal_made = true; out.portal = true; }
    }
    if (npc == kCain && string == kCainLast) quest::set(quest_bits, kQuest, 6, false);
    if (npc == kCain && string == kCainPortal) quest::set(quest_bits, kQuest, 8);
    return out;
}

auto TerrorQuest::talk(const QuestBits& quest_bits, int npc, bool expansion) const -> std::vector<QuestMsg> {
    using act4_detail::block_for;
    const bool tyrael_last = quest::bit(quest_bits, kQuest, 7), cain_last = quest::bit(quest_bits, kQuest, 6);
    if (!expansion) {
        if (tyrael_last && npc == kTyrael) return block_for(kBlocks[2], npc);
        if (cain_last && npc == kCain) return block_for(kBlocks[2], npc);
        if (tyrael_last) return npc == kCain ? block_for(kBlocks[3], npc) : std::vector<QuestMsg>{};
        if (cain_last) return npc == kTyrael ? block_for(kBlocks[3], npc) : std::vector<QuestMsg>{};
    }
    if (!quest::bit(quest_bits, kQuest, 0)) {
        if ((state > 3 && !quest::bit(quest_bits, kQuest, 13)) || !open || state == 0) return {};
        return state <= 2 ? block_for(kBlocks[state - 1], npc) : std::vector<QuestMsg>{};
    }
    std::vector<QuestMsg> out;
    if (!expansion) return out;
    if (!quest::bit(quest_bits, kQuest, 9)) {
        if (npc == kTyrael) out = block_for(kBlocks[4], npc);
        else if (npc == kCain) out = block_for(kBlocks[5], npc);
    }
    if (!quest::bit(quest_bits, kQuest, 8)) {
        auto more = npc == kCain ? block_for(kBlocks[4], npc) : npc == kTyrael ? block_for(kBlocks[5], npc) : std::vector<QuestMsg>{};
        out.insert(out.end(), more.begin(), more.end());
    }
    return out;
}

// The "!" (FUN_005b4450).
auto TerrorQuest::alert(const QuestBits& quest_bits, int npc, bool expansion) const -> bool {
    const bool done = quest::bit(quest_bits, kQuest, 0);
    if (npc == kTyrael) {
        if (!done && !quest::bit(quest_bits, kQuest, 15) && state == 1) return true;
        if (!expansion) return done && quest::bit(quest_bits, kQuest, 7);
        return done && !quest::bit(quest_bits, kQuest, 9);
    }
    if (npc == kCain) {
        if (!expansion) return done && quest::bit(quest_bits, kQuest, 6);
        return done && !quest::bit(quest_bits, kQuest, 8);
    }
    return false;
}

void TerrorQuest::join_more(QuestBits& quest_bits, bool expansion) {
    if (expansion && quest::bit(quest_bits, kQuest, 9) && !quest::bit(quest_bits, 0x1c, 0)) quest::set(quest_bits, kQuest, 9, false);
}

auto TerrorQuest::ready() const -> bool {
    for (const bool open_seal : seals) if (!open_seal) return false;
    return bosses_dead >= 3 && !released;
}

}  // namespace d2d::rules
