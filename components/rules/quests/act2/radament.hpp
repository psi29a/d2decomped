// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Radament's Lair (a2q1.cpp, the record at FUN_00599340): quest 9, given
// out from the start (state 1). Bits: 0 done, 1 reward due, 2 Atma told,
// 3 / 4 under way, 5 the Book of Skill due (cleared reading it), 13 took
// part, 14 killed by someone else, 15 closed.
// The kill's credit over the players (FUN_00598d40 the party's) is
// World::radament_died's; the chain on to the Seven Tombs (+0x10 13) is
// World's.
struct RadamentQuest {
    static constexpr int kQuest = 9, kAtma = monster_ids::kAtma, kLair = level_ids::kSewersLevel3, kRadament = monster_ids::kRadament;
    static constexpr int kInit = 304, kSuccess = 334;
    bool open = true;   // +9
    int state = 1;      // +0xc: 1 given out, 2 Atma spoke, 3 out of town, 4 Radament dead, 5 done
    int log = 0;        // +0xb
    int log_in = 0;     // quest steps to the kill's "return to Atma" (timer 0xc, LAB_00598f70)
    bool pending = false;          // data+8: Atma spoke, the log waits for the talk to close
    bool notified = false;         // data+9: FUN_00599420 sent log 2 with flag 1 once
    quest::Players rewarded;         // in the +0x1c list
    bool reward_closed = false;    // data+0x10: joined closed with the reward due
    bool news = false;             // the log sent to each player (FUN_00544300 flag 1, FUN_005988b0) since the World last took it

    // A player's bits for the state (LAB_005989e0).
    void mark(QuestBits& quest_bits) const;
    // The player joins.
    void join(QuestBits& quest_bits, QuestBits& game_bits, bool has_book);
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
    // A quest-clock step (QuestClock): the kill's timer (LAB_00598f70) sends log 3 (flag 1).
    void tick();
    // What `npc` says (FUN_00598c40): blocks at 0x739218 by the state
    // (0x7398fc: -1, 0, 1, 2, 3, 4); kind 2 a topic, else greets.
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // Atma's "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // The player heard `string` from `npc`.
    void said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, int player);
    // The talk with `npc` closed.
    void talk_closed(QuestBits& quest_bits, int npc);
    // The player went from level `from`: out of town.
    void enter(QuestBits& quest_bits, int from, int player);
    // Radament thinks in Sewers Level 3 (FUN_00599420, from FUN_005f2b10 at
    // 0x5f2c47): while open and state < 3 or log < 2, clears pending (+0xa8),
    // raises state to 3, sets log 2 (flag 1 the first time, data+9, then 0),
    // and returns true when each player's bits must be marked (0x5989e0).
    bool engaged(int level_id);
    // Radament died (FUN_00599020). The books to drop at him (one each for a
    // player due one without one, LAB_00598fa0); `took_part` (FUN_00598e20:
    // the player's room is Radament's or next to it) also plays the
    // class's act2_complete_radament (voice 0x32).
    struct Kill { int books = 0; bool took_part = false; };
    Kill killed(QuestBits& quest_bits, QuestBits& game_bits, bool nearby, bool has_book);
    // The Book of Skill read: only while bit 5 is set; it clears, and a skill point (stat 5).
    static bool read_book(QuestBits& quest_bits);
};

}  // namespace d2d::rules
