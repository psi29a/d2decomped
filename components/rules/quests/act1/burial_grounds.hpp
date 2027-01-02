// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Sisters' Burial Grounds, one game's (a1q2.cpp, the record at
// FUN_00591210). Quest 2; bits: 0 done, 1 reward due, 2 given, 3 / 4 in
// the Burial Grounds, 13 took part in the kill, 14 killed by someone
// else, 15 closed.
// The kill's credit over the players (participants, the party, the rest)
// is World::blood_raven_died's (World::kill_credit).
struct BurialQuest {
    static constexpr int kQuest = 2, kKashya = monster_ids::kKashya, kBurial = level_ids::kBurialGrounds, kBloodRaven = monster_ids::kBloodRaven;
    bool open = true;   // +9: closed in this game when the player's done it (FUN_00546270)
    int state = 0;      // +0xc: 0 closed, 1 given out, 2 Kashya spoke, 3 Burial Grounds, 4 Blood Raven dead, 5 done
    int log = 0;        // +0xb
    int log_in = 0;     // quest steps to the kill's "return to Kashya" (timer 0xf, LAB_00590bf0), 0 not running
    bool news = false;  // the log sent to each player (FUN_00544300 flag 1, FUN_00590830) since the World last took it
    bool pending = false;    // data+3: Kashya gave it, the log waits for the talk to close
    quest::Players rewarded;   // in the +0x1c list: took the reward, still in town

    // A player's bits for the state (LAB_00590890).
    void mark(QuestBits& quest_bits) const;
    // The player joins; a done or closed quest is shut for the game.
    void join(const QuestBits& quest_bits);
    // The chain reaches it: the Den's done or closed.
    bool chain();
    // The quest log's state (+0xd 4).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
    // A quest-clock step (QuestClock): the kill's timer (LAB_00590bf0) sends log 3 (flag 1).
    void tick();
    // What `npc` says about it (FUN_00590b10): blocks at 0x736ce8 by the
    // state (0x737180: -1, 0, 1, 2, 3, 4).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The balloon over `npc`.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // The player heard `string` from `npc`.
    bool said(QuestBits& quest_bits, int npc, int string, int player);
    // The talk with `npc` closed.
    void talk_closed(QuestBits& quest_bits, int npc);
    // The player went from level `from` to `dest`.
    void enter(QuestBits& quest_bits, int from, int dest, int player);
    // Blood Raven died.
    bool killed(QuestBits& quest_bits, bool nearby);
};

}  // namespace d2d::rules
