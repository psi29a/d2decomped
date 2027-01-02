// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of den.hpp's functions; their notes are in the header.
#include "den.hpp"

#include <quest.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<DenQuest::E> DenQuest::kBlocks[5] = {
    { { 148, 64, true } },
    { { 148, 65, false }, { 155, 70, false }, { 147, 69, false }, { 150, 66, false }, { 154, 67, false } },
    { { 150, 72, false }, { 155, 75, false }, { 154, 73, false }, { 148, 71, false }, { 147, 74, false } },
    { { 150, 77, false }, { 155, 80, false }, { 154, 78, false }, { 148, 76, true }, { 147, 79, false } },
    { { 155, 80, false }, { 154, 78, false }, { 147, 79, false } },
};

// The player joins: the state from their flags (LAB_00590690).
auto DenQuest::join(const QuestBits& quest_bits) -> void {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) { active = false; return; }
    if (quest::bit(quest_bits, kQuest, 4)) { log = 2; state = 3; }
    else if (quest::bit(quest_bits, kQuest, 3)) { state = 3; log = 1; }
    else if (quest::bit(quest_bits, kQuest, 2)) { state = 2; log = 1; }
}

// Into the Den (FUN_00590470, level 8).
auto DenQuest::enter_den(QuestBits& quest_bits) -> void {
    const bool bumped = state == 1 || state == 2;
    if (bumped) quest::state_to(state, 3);
    if (log < 2) { log = 2; news = true; closing = false; }   // flag 1 (0x5904d3), +0xa8 cleared
    else if (!bumped) return;
    mark(quest_bits);
}

auto DenQuest::talk(const QuestBits& quest_bits, int npc) const -> std::vector<QuestMsg> {
    int block = 3;
    if (!quest::bit(quest_bits, kQuest, 1)) {
        if (quest::bit(quest_bits, kQuest, 0) || (state > 3 && !quest::bit(quest_bits, kQuest, 13))) return {};
        block = state - 1;                    // 0x736cd0: -1, 0, 1, 2, 3, 4
        if (block < 0 || block > 4) return {};
    }
    std::vector<QuestMsg> out;
    for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// Whether `npc` has something to say about it — the balloon over its
// head (FUN_005905b0, asked per NPC by FUN_00544590): Akara, before
// she's given it or while the reward is due.
auto DenQuest::alert(const QuestBits& quest_bits, int npc) const -> bool {
    if (npc != kAkara || quest::bit(quest_bits, kQuest, 0)) return false;
    return (state == 1 && !quest::bit(quest_bits, kQuest, 1)) || quest::bit(quest_bits, kQuest, 1);
}

// A Den monster died (FUN_00590260): its log 4 sends are flag 1.
auto DenQuest::killed(int remaining, bool all_up) -> Kill {
    if (state >= 4) return Kill::none;                   // its callback's gone once cleared
    if (all_up && remaining == 0) {
        quest::state_to(state, 4);
        closing = false;                                 // +0xa8 cleared
        return Kill::cleared;
    }
    if (all_up && remaining < 6) {
        log = 4;                                         // "Monsters remaining: N"
        news = true;                                     // flag 1, each death (0x59041d)
        closing = false;
        return Kill::few;
    }
    if (log != 4 || remaining <= 5) return Kill::none;
    news = true;                                         // sent again (0x590455)
    return Kill::few;
}

// The clear's credit for one player neither done nor due: a participant
// bits 13 and 1, the reward due (FUN_005455f0), any other bit 14 (cleared
// by someone else, FUN_00590080). True: a participant's.
auto DenQuest::credit(QuestBits& quest_bits, bool listed) -> bool {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return false;
    quest::set(quest_bits, kQuest, listed ? 13 : 14);
    if (listed) quest::set(quest_bits, kQuest, 1);
    return listed;
}

// The player heard `string` from `npc` (FUN_0058fdd0, packet 0x31).
// True: Akara's reward — a skill point (stat 5 + 1), done; quest 41
// (her respec) opens; bits 2..11 cleared (FUN_0065c3e0). The state
// going to 5 runs the chain (+0xf0), then log 13 (FUN_0058fbe0).
auto DenQuest::said(QuestBits& quest_bits, int npc, int string) -> bool {
    if (npc != kAkara) return false;
    if (string == 64) { told = true; quest::state_to(state, 2); mark(quest_bits); return false; }   // data +0x86
    if (string != 76 || !quest::bit(quest_bits, kQuest, 1)) return false;
    if (quest::bit(quest_bits, kQuest, 13)) {
        if (state != 5) { quest::state_to(state, 5); log = 0xd; }
        closing = false;                                 // +0xa8 cleared
    }
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
    quest::set(quest_bits, kRespecQuest, 13);
    quest::set(quest_bits, kRespecQuest, 1);
    for (int bit = 2; bit < 12; ++bit) quest::set(quest_bits, kQuest, bit, false);
    return true;
}

// The talk with `npc` closed (LAB_0058fc40, the +0xa8 hook): Akara's, after her 64 (data +0x86): log 1
// (flag 1, 0x58fc6f); the hook's cleared then.
auto DenQuest::talk_closed(int npc) -> void {
    if (npc != kAkara || !closing || !told) return;
    log = 1; news = true;
    told = closing = false;
}

// The player went from town (level 1) to a level other than the Den (FUN_00590470): at state 2, one
// neither done nor due puts it under way (state 3, every player's bits by the log as it stands), then
// log 1 unless it is (flag 1, 0x590595; +0xa8 cleared).
auto DenQuest::left_town(QuestBits& quest_bits) -> void {
    if (state != 2 || quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    quest::state_to(state, 3);
    mark(quest_bits);
    if (log == 1) return;
    log = 1; news = true;
    closing = false;
}

void DenQuest::mark(QuestBits& quest_bits) const {
    if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 1)) return;
    if (state == 2) quest::set(quest_bits, kQuest, 2);
    if (state == 3) quest::set(quest_bits, kQuest, log == 1 ? 3 : 4);
}

}  // namespace d2d::rules
