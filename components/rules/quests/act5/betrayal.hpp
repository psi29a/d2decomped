// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act5.md.
#pragma once

#include <act5/shared.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Betrayal of Harrogath (a5q4.cpp, word 0x26, record 0x22, FUN_0058bb20).
// State: 0 shut, 1 open (a5q3's chain), 2 Anya told (20137), 3 Harrogath
// after, 4 Nihlathak dead, 5 rewarded (20148, bit 4: her personalizing
// then due).
struct BetrayalQuest {
    static constexpr int kQuest = 0x26, kAnya = act5_detail::kAnya, kNihlathak = 0x20e;   // nihlathakboss
    static constexpr int kTold = 20137, kReward = 20148;
    bool open = true;
    int state = 0, log = 0;
    bool told_heard = false;       // data +0x86
    bool portal_due = false;       // data +0x87: Anya's portal at her talk's close
    bool portal_made = false;      // data +0x88
    // data +0x89: her portal to be tried again on her think (try_portal_again),
    // set when the quest is shut and the player lacks the Halls of Pain waypoint.
    bool portal_again = false;
    bool news = false;

    // The player joins. `halls_of_pain`: the player has level 123's waypoint.
    void join(const QuestBits& quest_bits, bool halls_of_pain);
    // Anya's think in act 5: whether her portal is to be tried again (data +0x89).
    [[nodiscard]] bool try_portal_again(int act) const { return portal_again && act == 4; }
    // a5q3's chain (FUN_0058b140): 0 → 1.
    void opened() { if (open && state == 0) quest::state_to(state, 1); }
    // A level change: out of Harrogath at 2 → 3; into the temple (121) with the log 1 → 2.
    void enter(QuestBits& quest_bits, int from, int into);
    // Nihlathak died (FUN_0058b7a0): bits 13 and 1 for those in his room or
    // one by it with Prison of Ice done or due (FUN_0058b4a0), 14 the rest
    // (FUN_0058b6d0); state 4; the log 4 eight ticks on (FUN_00543f10 ->
    // FUN_0058b770: log_timer), once.
    static constexpr int kLogTicks = 8;
    bool killed(QuestBits& quest_bits, bool about);
    void log_timer() { if (log != 4) { log = 4; news = true; } }
    // Nihlathak's think (FUN_005ee5d0 -> FUN_0058bc40, each think): open and the log under 3, the log 3 sent
    // (0x58bc6d, FUN_00544300 flag 1; FUN_0058aea0 is quest_log_goes_to's filter). Its record +0x14 cleared there,
    // as at every send of this record, has no field here.
    void nihlathak_think() { if (open && log < 3) { log = 3; news = true; } }
    bool timer_set = false;        // data +0x85
    // Anya's talk closes: the log 1 after 20137; true when her portal to the temple is to open.
    bool talk_closed(int npc);
    // Heard: whether the chain (a5q5) opens.
    bool said(QuestBits& quest_bits, int npc, int string);
    // Anya's personalizing used (FUN_0058bc00): done.
    void personalized(QuestBits& quest_bits) { quest::set(quest_bits, kQuest, 0); quest::set(quest_bits, kQuest, 1, false); }
    // Blocks (0x734ac8 by 0x7350e8; FUN_0058b2c0): Prison of Ice done or due.
    static const std::vector<act5_detail::Entry> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc) const;
    // The "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // The log.
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const;
};

}  // namespace d2d::rules
