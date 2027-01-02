// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act4.md.
#pragma once

#include <act4/shared.hpp>
#include <quest.hpp>

#include <array>
#include <utility>
#include <vector>

namespace d2d::rules {

// Terror's End (a4q2.cpp, word 0x1a, FUN_005b54c0). State: 0 shut, 1 open
// (a4q3's chain), 2 Tyrael told (681), 3 in the fortress after or in the
// Chaos Sanctuary. The five seals (objects 392..396) each open once; three
// make their superunique (0x24 Infector of Souls, 0x25 Lord De Seis, 0x26
// Grand Vizier of Chaos); all five open and those three dead release Diablo:
// the sanctuary's other monsters die, Diablo comes on the release timer's 10th run at his start
// point (object 255). His death: bits 13 and 0; classic bits 6 / 7 (Cain's
// and Tyrael's last words) and the next difficulty; LoD Tyrael's portal.
struct TerrorQuest {
    static constexpr int kQuest = 0x1a, kTyrael = act4_detail::kTyrael, kCain = act4_detail::kCain, kDiablo = 0xf3;
    static constexpr int kTold = 681, kTyraelLast = 684, kCainLast = 685, kTyraelPortal = 20000, kCainPortal = 20001;
    static constexpr std::array<int, 3> kSealBosses{ 0x24, 0x25, 0x26 };   // [0x744304]+0xb28.., by seal op 54 / 55 / 56
    static constexpr int kStartPoint = 255;   // object 255
    // The release's timer (FUN_005b4be0): 1 tick, run again till Diablo
    // comes; he comes once its run count (+0x18) is past 9.
    static constexpr int kReleaseTicks = 1, kReleaseRuns = 10;
    bool open = true;
    int state = 0, log = 0;
    std::array<bool, 5> seals{};   // data +0xc..+0x10 (objects 392..396)
    int bosses_dead = 0;           // data +0x48
    bool released = false;         // data +0x13
    bool armed = false;            // data +2: the release's timer runs
    int release_runs = 0;          // data +0x18: its runs
    int release_steps = 0;         // quest steps since it last ran
    bool diablo_due = false, diablo_made = false, dead = false;
    bool portal_due = false, portal_made = false;   // data +0x44 / +0x45
    quest::Players rewarded;
    bool heard = false;            // data +0: Tyrael's 681 heard
    bool news = false;             // the log sent again (FUN_00544300 flag 1)

    // Its +0xd8 (LAB_005b5030), and the first part of its +0xd4: in LoD, a
    // player who heard Tyrael's way on (bit 9) without word 0x1c bit 0
    // (0x5b50a2..0x5b50c3) hears it again: bit 9 cleared.
    static void join_more(QuestBits& quest_bits, bool expansion);
    // The player joins.
    void join(QuestBits& quest_bits, bool expansion);
    void mark(QuestBits& quest_bits) const {   // FUN_005b4560
        if (quest::bit(quest_bits, kQuest, 0)) return;
        if (state == 2) quest::set(quest_bits, kQuest, 2);
        if (state == 3) quest::set(quest_bits, kQuest, log == 1 ? 3 : 4);
    }
    void opened() { if (open && state == 0) quest::state_to(state, 1); }   // LAB_005b4530
    void enter(QuestBits& quest_bits, int into);
    // Tyrael's talk closes (FUN_005b4f90) with 681 heard: log 1, sent.
    void talk_closed(int npc) { if (npc == kTyrael && std::exchange(heard, false)) { log = 1; news = true; } }
    // A seal opened: whether all five are open and the three bosses dead.
    bool seal(int object_id);
    bool boss_died() { ++bosses_dead; return ready(); }     // FUN_005b52e0, a bound non-Diablo
    [[nodiscard]] bool ready() const;
    // Released (FUN_005b52e0 / FUN_005b5630): +0x18 0, +2 1, the 1-tick timer.
    void arm() { armed = true; release_runs = 0; release_steps = 0; }
    // A quest-clock step.
    bool release_step();
    void diablo_came() { armed = false; diablo_made = true; }   // +2 0, returns 1
    // Diablo died: whether the classic ending (bits 6 / 7 and the next difficulty) applies.
    void diablo_died(QuestBits& quest_bits, bool expansion, int player);
    struct Heard { bool portal = false; };
    Heard said(QuestBits& quest_bits, int npc, int string, bool expansion);
    // Blocks (0x73dbb8; FUN_005b4790, by state 0x73d56c).
    static const std::vector<act4_detail::Entry> kBlocks[6];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool expansion) const;
    // The "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, bool expansion) const;
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
};

}  // namespace d2d::rules
