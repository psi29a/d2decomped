// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// The Den of Evil, one game's (the quest record at FUN_00590720). Quest 1
// in the flags; bits: 0 done, 1 reward due, 2 given, 3 / 4 in the Den,
// 13 cleared in this game, 14 cleared by someone else, 15 closed.
struct DenQuest {
    static constexpr int kQuest = 1, kAkara = monster_ids::kAkara, kDen = level_ids::kDenOfEvil;
    quest::Players participants;   // data list: each player who killed one of its monsters (FUN_00545200)
    int state = 1;      // +0xc: 1 not given, 2 given, 3 in the Den, 4 cleared, 5 rewarded
    int log = 0;        // +0xb
    bool active = true; // +9: off when the player joins with it done or closed (FUN_00546270)
    bool news = false;  // the log sent to each player (FUN_00544300 flag 1, FUN_0058fbe0) since the World last took it
    bool told = false;  // data +0x86: Akara gave it, the log waits for the talk to close
    bool closing = true;   // +0xa8: the talk-close hook, until it fires or the log moves on

    // A player's bits for the state (LAB_0058fc90).
    void mark(QuestBits& quest_bits) const;
    // The player joins: the state from their flags.
    void join(const QuestBits& quest_bits);
    // The chain reached it (+0xf0, FUN_00590620). True: it passes on to
    // quest 2's (+0x10).
    [[nodiscard]] bool chain() const { return state == 5 || !active; }
    // The quest log's state (+0xd 4).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
    // Into the Den.
    void enter_den(QuestBits& quest_bits);
    // What `npc` (MonStats hcIdx) says about it (FUN_0058ff90): the block
    // for the state (0x736cd0), or "successful" while the reward is due;
    // the blocks at 0x7366b0.
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc) const;
    // Whether `npc` has something to say about it — the balloon over its head: Akara, before she's given it or
    // while the reward is due.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // A monster died at `player`'s hand (FUN_00590260: added to the list
    // unless there).
    void took_part(int player) { if (state < 4 && active) participants.add(player); }
    // `player` left the game: out of the list (LAB_005901f0).
    void left(int player) { participants.remove(player); }
    // A monster died; `remaining` are the Den's left (level +0x2cc - +0x2d0)
    // (FUN_00590260, at each death). 0: cleared (each player's credit
    // follows). Only once `all_up`, every populatable Den room populated (its
    // record +4 against FUN_00642be0's count). Under 6 the count is sent
    // (log 4, FUN_0058fbe0); at log 4 with 6 or more (a monster back up) it's
    // sent again, populated or not.
    enum class Kill { none, few, cleared };
    Kill killed(int remaining, bool all_up);
    // The clear's credit for one player neither done nor due: a participant bits 13 and 1, the reward due, any
    // other bit 14.
    static bool credit(QuestBits& quest_bits, bool listed);
    // The player heard `string` from `npc`.
    bool said(QuestBits& quest_bits, int npc, int string);
    // The talk with `npc` closed: after Akara gave it, log 1.
    void talk_closed(int npc);
    // The player left town for a level other than the Den: given, it's under way (state 3), log 1.
    void left_town(QuestBits& quest_bits);
};

}  // namespace d2d::rules
