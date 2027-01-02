// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of burial_grounds.hpp's functions; their notes are in the header.
#include "burial_grounds.hpp"

#include <quest.hpp>
#include <quest_clock.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<BurialQuest::E> BurialQuest::kBlocks[5] = {
    { { kKashya, 81, true } },
    { { kKashya, 82, false }, { 155, 86, false }, { 154, 83, false }, { 148, 85, false }, { 147, 84, false } },
    { { kKashya, 87, false }, { 155, 91, false }, { 154, 89, false }, { 148, 88, false }, { 147, 90, false } },
    { { kKashya, 92, true }, { 155, 96, false }, { 154, 94, false }, { 148, 93, false }, { 147, 95, false } },
    { { 155, 96, false }, { kKashya, 92, false }, { 148, 93, false }, { 147, 95, false } },
};

// The player joins (LAB_00591180); a done or closed quest is shut for
// the game (FUN_00546270 → FUN_00544410).
auto BurialQuest::join(const QuestBits& quest_bits) -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) { open = false; return; }
    if (quest::bit(quest_bits, kQuest, 4)) { log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

// The chain reaches it (FUN_005910f0): the Den's done or closed. True:
// it passes on to quest 4's (+0x10).
auto BurialQuest::chain() -> bool {
    if (state == 0 && open) quest::state_to(state, 1);
    return state == 5 || !open;
}

auto BurialQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    if (quest::bit(quest_bits, kQuest, 1)) block = 3;
    else if (rewarded.has(player)) block = 4;
    else if (state >= 1 && state <= 3 && !quest::bit(quest_bits, kQuest, 0)) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// The balloon over `npc` (FUN_00591080).
auto BurialQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (npc != kKashya || quest::bit(quest_bits, kQuest, 0)) return false;
    return (state == 1 && !quest::bit(quest_bits, kQuest, 1)) || quest::bit(quest_bits, kQuest, 1);
}

// The player heard `string` from `npc` (FUN_00590980). True: Kashya's
// reward — done, and a free hireling (FUN_00579180). The state going
// to 5 runs the chain (+0xf0).
auto BurialQuest::said(QuestBits& quest_bits, int npc, int string, int player) -> bool {
    if (npc != kKashya) return false;
    if (string == 81) { pending = true; quest::state_to(state, 2); mark(quest_bits); return false; }
    if (string != 92 || !quest::bit(quest_bits, kQuest, 1)) return false;
    if (quest::bit(quest_bits, kQuest, 13) && state != 5) { log = 0xd; quest::state_to(state, 5); }
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
    rewarded.add(player);
    return true;
}

// The talk with `npc` closed (LAB_00590920).
auto BurialQuest::talk_closed(QuestBits& quest_bits, int npc) -> void {
    if (npc != kKashya || !pending) return;
    log = 1; pending = false; news = true;               // flag 1 (0x59094c)
    mark(quest_bits);
}

// The player went from level `from` to `dest` (FUN_00590fa0).
auto BurialQuest::enter(QuestBits& quest_bits, int from, int dest, int player) -> void {
    if (dest == kBurial && open) {
        const bool bumped = state < 3;
        if (bumped) quest::state_to(state, 3);
        if (log <= 1) { log = 2; news = true; mark(quest_bits); return; }   // flag 1 (0x590ff4)
        if (bumped) { mark(quest_bits); return; }
    }
    if (from != 1) return;
    rewarded.remove(player);                         // FUN_00545310
    if (state == 2 && !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1)) { quest::state_to(state, 3); mark(quest_bits); }
}

// Blood Raven died (FUN_00590ec0). True: the player's kill for it
// (FUN_00590c40, bits 13 and 1) — the class's act1_complete_burial
// (event 0x22). `near`: the player's room is the killer's or next to it.
auto BurialQuest::killed(QuestBits& quest_bits, bool nearby) -> bool {
    if (!open) return false;
    quest::state_to(state, 4);
    const bool first = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    if (first && nearby) { quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1); }
    else if (first) quest::set(quest_bits, kQuest, 14);             // LAB_00590dd0
    log_in = quest_timer_steps(0xf);
    pending = false;                          // +0xa8 = 0
    return first && nearby;
}

void BurialQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, log == 1 ? 3 : 4);
}

void BurialQuest::tick() {
    if (log_in > 0 && --log_in == 0) { log = 3; news = true; }
}

}  // namespace d2d::rules
