// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of izual.hpp's functions; their notes are in the header.
#include "izual.hpp"

#include <act4/shared.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<act4_detail::Entry> IzualQuest::kBlocks[5] = {
    { { 367, 670, true } },
    { { 367, 671, false }, { 246, 672, false } },
    { { 367, 673, false }, { 246, 674, false } },
    { { 367, 676, true }, { 246, 677, false }, { 406, 675, true } },
    { { 367, 676, false }, { 246, 677, false } },
};

// The player joins (LAB_005b4220).
auto IzualQuest::join(const QuestBits& quest_bits) -> void {
    open = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 15);
    if (!open) return;
    if (quest::bit(quest_bits, kQuest, 4)) { ghost_told = true; log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

// The fortress entered (LAB_005b4140): state 2 → 3.
auto IzualQuest::enter(QuestBits& quest_bits, int into) -> void {
    if (into != act4_detail::kFortress || state != 2 || quest::bit(quest_bits, kQuest, 0)) return;
    quest::state_to(state, 3);
    if (log == 0) log = 1;
    mark(quest_bits);
}

// Izual died (FUN_005b4020): state 4; unless the record is shut, the killer's
// bits 13 and 1 (reward due) unless done or due, and his ghost due 3 ticks on
// (LAB_005b3e60).
auto IzualQuest::killed(QuestBits& quest_bits, float x, float y) -> void {
    quest::state_to(state, 4);
    if (!open) return;
    if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) {
        quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1);
        act4_detail::clear_steps(quest_bits, kQuest);
    }
    ghost_due = true; spot_x = x; spot_y = y;
}

auto IzualQuest::said(QuestBits& quest_bits, int npc, int string, int player) -> Heard {
    Heard out;
    if (npc == kTyrael && string == kTold) { quest::state_to(state, 2); heard = true; mark(quest_bits); }
    if (npc == kTyrael && string == kReward && quest::bit(quest_bits, kQuest, 1)) {
        if (quest::bit(quest_bits, kQuest, 13) && state != 5) { quest::state_to(state, 5); log = 13; out.chain = true; }
        quest::set(quest_bits, kQuest, 0); quest::set(quest_bits, kQuest, 1, false);
        act4_detail::clear_steps(quest_bits, kQuest);
        out.skill_points = kSkillPoints;
        rewarded.add(player);
    }
    if (npc == kGhost && string == kGhostSpeech) {
        quest::set(quest_bits, kQuest, 5);
        ghost_told = true;   // FUN_005b39a0 sets data +0x12: the ghost may leave (FUN_005b43f0)
        if (log != 4) { log = 4; news = true; }
    }
    return out;
}

auto IzualQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    if (npc == kGhost && !quest::bit(quest_bits, kQuest, 5)) return act4_detail::block_for(kBlocks[3], npc);
    int block = -1;
    if (quest::bit(quest_bits, kQuest, 1)) block = 3;
    else if (rewarded.has(player)) block = 4;
    else if (quest::bit(quest_bits, kQuest, 0) || (state > 3 && !quest::bit(quest_bits, kQuest, 13)) || !open) block = -1;
    else if (state >= 1 && state <= 5) block = state - 1;
    return block >= 0 ? act4_detail::block_for(kBlocks[block], npc) : std::vector<QuestMsg>{};
}

// The "!" (FUN_005b37f0).
auto IzualQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (!open || quest::bit(quest_bits, kQuest, 0)) return false;
    if (npc == kTyrael) return quest::bit(quest_bits, kQuest, 1) || state == 1;
    return npc == kGhost && !quest::bit(quest_bits, kQuest, 5);
}

void IzualQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, ghost_told ? 4 : 3);
}

}  // namespace d2d::rules
