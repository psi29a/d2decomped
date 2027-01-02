// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <vector>

namespace d2d::rules {

// Sisters to the Slaughter, one game's (a1q6.cpp, the record at
// FUN_00596990). Quest 6; bits: 0 done, 1 reward due, 2 given, 3 / 4 in
// the Catacombs, 13 took part, 14 cleared by someone else, 15 closed.
struct AndyQuest {
    static constexpr int kQuest = 6, kCain = monster_ids::kCampCain, kAkara = monster_ids::kAkara, kKashya = monster_ids::kKashya,
                         kWarriv = monster_ids::kWarriv, kAndariel = monster_ids::kAndariel;
    int state = 0;      // +0xc: 0 init, 1 available, 2 Cain gave it, 3 Catacombs, 4 Andariel dead, 5 done
    int log = 0;        // +0xb
    int start_in = 0;   // quest steps to the start timer (0x14, then 0x596580), 0 not running
    bool active = true; // +9: off when the player joins with it done or closed (FUN_00546270)
    int after_kill = 0; // +0x192: 1 at Andariel's death, +1 each time her timer (0x596500, 1 tick) runs; 0 not running
    int after_kill_steps = 0;   // quest steps since that timer last ran
    quest::Players cain, akara, kashya;   // data +0x000 / +0x084 / +0x108: players with her death's news for them (FUN_00596260)
    quest::Players rewarded;              // rec+0x1c
    bool leave_hook = false;              // rec+0xc8 (LAB_005961c0): set only at her death
    bool cain_pending = false;   // +0x195: Cain gave it, the log waits for the talk to close
    bool news = false;           // the log sent to each player (FUN_00544300 flag 1, FUN_00595b20) since the World last took it

    // A player's bits for the state (0x595bd0).
    void mark(QuestBits& quest_bits) const;
    // The player joins.
    void join(const QuestBits& quest_bits);
    // The chain reached it (+0xf0, FUN_005968e0): the start timer runs. It
    // passes on no further (+0x10 is 0x25, the next act's).
    void chain() { if (state == 0 && active) start_in = quest_timer_steps(0x14); }
    // The quest log's state (+0xd 4).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
    // A quest-clock step (QuestClock).
    int tick();
    // What `npc` says about it (FUN_00595e20): blocks at 0x7382e0 by the
    // state (0x7382c4: -1, 0, 1, 2, 3, 4).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The balloon over `npc`.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, int player) const;
    // The player heard `string` from `npc`.
    bool said(QuestBits& quest_bits, int npc, int string, int player);
    // The talk with `npc` closed.
    void talk_closed(int npc);
    // The player went from level `from` to `dest`.
    // True: every player in the game is marked. `player` leaves the paid list on the way out of town.
    bool enter(QuestBits& quest_bits, int from, int dest, int player = 0);
    // Andariel died.
    bool killed(QuestBits& quest_bits);
    // A player in her level at her death: Cain, Akara and Kashya have news for them, unless they're done or
    // closed.
    void in_lair(const QuestBits& quest_bits, int player);
    // Her quest drop's codes (0x7361dc chipped, 0x736444 standard), by lo % 7.
    static constexpr const char* kChipped[7] = { "gcv", "gcr", "gcb", "gcy", "gcg", "gcw", "skc" };
    static constexpr const char* kStandard[7] = { "gsv", "gsr", "gsb", "gsy", "gsg", "gsw", "sku" };
};

}  // namespace d2d::rules
