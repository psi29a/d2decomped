// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of summoner.hpp's functions; their notes are in the header.
#include "summoner.hpp"

#include <quest.hpp>
#include <quest_clock.hpp>

#include <vector>

namespace d2d::rules {

const std::vector<SummonerQuest::E> SummonerQuest::kBlocks[3] = {
    { { 176, 414, false }, { 175, 413, false }, { 198, 408, false }, { 199, 417, false }, { 177, 410, false }, { 202, 411, false },
      { 244, 418, false }, { 210, 412, false }, { 201, 409, false }, { 200, 415, false }, { 178, 416, false } },
    { { 176, 427, true }, { 175, 424, true }, { 198, 419, true }, { 199, 423, true }, { 177, 422, true }, { 202, 426, true },
      { 244, 429, true }, { 210, 425, true }, { 201, 421, true }, { 200, 420, true }, { 178, 428, true } },
    { { 176, 427, false }, { 175, 424, false }, { 198, 419, false }, { 199, 423, false }, { 177, 422, false }, { 202, 426, false },
      { 244, 429, false }, { 210, 425, false }, { 201, 421, false }, { 200, 420, false }, { 178, 428, false } },
};

// He first goes for a player (FUN_0059c330): under log 2, log 2 (flag 1, 0x59c389).
auto SummonerQuest::engaged(QuestBits& quest_bits) -> void {
    if (!open) return;
    started = true;
    if (state == 0) quest::state_to(state, 1);
    if (log < 2) { log = 2; news = true; mark(quest_bits); }
}

// He died (FUN_0059c150). True: the player took part (FUN_0059be70:
// their room is his or next to it): bits 13 and 1; else bit 14
// (LAB_0059c0f0).
auto SummonerQuest::killed(QuestBits& quest_bits, bool nearby) -> bool {
    if (!open) return false;
    quest::state_to(state, 2);
    if (log_in == 0) log_in = quest_timer_steps(3);
    const bool first = !quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1);
    if (first && nearby) { quest::set(quest_bits, kQuest, 13); quest::set(quest_bits, kQuest, 1); return true; }
    if (first) quest::set(quest_bits, kQuest, 14);
    return false;
}

// A quest-clock step. The timer (LAB_0059bfd0) runs twice: first (data+9
// clear) each player with bit 13 in the Sanctuary says act2_complete_summoner
// (voice 0x33, LAB_0059bf80) and it goes again 3 ticks on (returns 0, at
// 0x59bfee); then log 4 (FUN_00544300 at 0x59c006) and it's done. True: the
// voice.
auto SummonerQuest::tick() -> bool {
    if (log_in == 0 || --log_in > 0) return false;
    if (!voiced) { voiced = true; log_in = quest_timer_steps(3); return true; }
    if (open) { log = 4; news = true; }
    return false;
}

// FUN_0059bbc0: the reward due → block 1; rewarded → 2; else by the
// state (0x73b278: -1, 0, 1, 2).
auto SummonerQuest::talk(const QuestBits& quest_bits, int npc, int player) const -> std::vector<QuestMsg> {
    int block = -1;
    const bool b13 = quest::bit(quest_bits, kQuest, 13);
    if (quest::bit(quest_bits, kQuest, 1)) block = 1;
    else if (rewarded.has(player)) block = 2;
    else if (open && state != 0 && !(quest::bit(quest_bits, kQuest, 0) && !b13) && !(state > 1 && !b13)) block = state - 1;
    std::vector<QuestMsg> out;
    if (block >= 0 && block < 3)
        for (const auto& entry : kBlocks[block]) if (entry.npc == npc) out.push_back({ entry.string, entry.greet });
    return out;
}

// The town's thanks heard (FUN_0059bd70): with bit 1 and 13, log 0xd (flag 1, 0x59be04).
auto SummonerQuest::said(QuestBits& quest_bits, QuestBits& game_bits, int string, int player) -> void {
    if (string < kThanksFirst || string > kThanksLast || !quest::bit(quest_bits, kQuest, 1)) return;
    if (quest::bit(quest_bits, kQuest, 13)) { log = 0xd; news = true; quest::set(game_bits, kQuest, 13); quest::state_to(state, 3); }
    rewarded.add(player);
    quest::set(quest_bits, kQuest, 0);
    quest::set(quest_bits, kQuest, 1, false);
}

}  // namespace d2d::rules
