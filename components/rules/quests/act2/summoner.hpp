// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <algorithm>
#include <array>
#include <vector>

namespace d2d::rules {

// The Summoner (a2q5.cpp, the record at FUN_0059c280): quest 13. Opened
// when he first goes for a player (FUN_005f85c0 -> FUN_0059c330); his
// death credits the players by him; the town's thanks finish it. Bits: 0
// done, 1 reward due, 2 under way, 13 took part, 14 by others, 15 closed.
// The kill's credit over the players is World::act2_kill's (kill_credit).
struct SummonerQuest {
    static constexpr int kQuest = 13, kSummoner = monster_ids::kSummoner, kSanctuary = level_ids::kArcaneSanctuary;
    static constexpr int kThanksFirst = 419, kThanksLast = 429;
    bool open = true;
    int state = 0;             // +0xc: 1 under way, 2 he's dead, 3 done
    int log = 0;
    bool started = false;      // data+1
    int log_in = 0;            // data+8: the death's 3-tick timer (LAB_0059bfd0), in quest steps
    bool voiced = false;       // data+9: its first run, the voice, done; the next sets the log
    bool news = false;         // the log sent to each player (FUN_00544300 flag 1, FUN_0059bcb0) since the World last took it
    quest::Players rewarded;
    void mark(QuestBits& quest_bits) const {   // LAB_0059bd10
        if (!quest::bit(quest_bits, kQuest, 0) && !quest::bit(quest_bits, kQuest, 1) && state == 1) quest::set(quest_bits, kQuest, 2);
    }
    void engaged(QuestBits& quest_bits);
    void join(const QuestBits& quest_bits) {   // LAB_0059c220
        if (quest::bit(quest_bits, kQuest, 0) || quest::bit(quest_bits, kQuest, 15)) { open = false; return; }
        if (quest::bit(quest_bits, kQuest, 2)) { log = 2; state = 1; }
    }
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 2); }
    // He died.
    bool killed(QuestBits& quest_bits, bool nearby);
    // A quest-clock step.
    bool tick();
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[3];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    [[nodiscard]] static bool alert(const QuestBits& quest_bits, int npc) {   // FUN_0059bb40
        static constexpr std::array<int, 10> kTown{ 176, 175, 199, 177, 202, 244, 210, 201, 200, 178 };
        return std::ranges::find(kTown, npc) != kTown.end() && quest::bit(quest_bits, kQuest, 1);
    }
    void said(QuestBits& quest_bits, QuestBits& game_bits, int string, int player);
    void enter(int from, int dest, int player) { if (open && dest >= level_ids::kLutGholein && from == level_ids::kLutGholein) rewarded.remove(player); }   // LAB_0059c200
};

}  // namespace d2d::rules
