// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act5.md.
#pragma once

#include <act5/shared.hpp>
#include <quest.hpp>

#include <array>
#include <utility>
#include <vector>

namespace d2d::rules {

// Eve of Destruction (a5q6.cpp, word 0x28, record 0x24, FUN_0058e500).
// State: 0 shut, 2 open (a5q5's chain, LAB_0058e390), 3 out of Harrogath
// after, 5 Baal dead. Baal on his throne (baalthrone, the BaalThrone think
// FUN_005ef320) sends his five Subjects (superuniques 61..65), each when the
// room's clear; then he's baalcrabstairs (0x22f), walking into the
// Worldstone Chamber's portal (object 563, the BaalToStairs think
// FUN_005ef620: record +0x86, the log 3), which then lets players through
// (OperateFn 70). Baal (baalcrab, bound to 0x24) dead (FUN_0058df20): those
// in the Chamber get bits 13 and 0 and the next difficulty (FUN_0058dd30),
// the rest bit 14; the log 4. Tyrael (0x209) comes as Baal's light fades
// (missile 625's end, 650 frames: FUN_0058e920); his talk closed, the last
// portal (object 565, OperateFn 72) home: bit 10. Log: 1 told, 2 the Throne,
// 3 Baal gone in, 4 dead.
struct EveQuest {
    static constexpr int kQuest = 0x28, kTyrael = 0x209, kCain = act5_detail::kCain, kThrone = 131, kChamber = 132;
    static constexpr int kChamberPortal = 563, kThronePortal = 569, kLastPortal = 565, kWaves = 5, kFirstSubject = 61;   // 563 / 569: both OperateFn 70
    static constexpr int kBaalThrone = 543, kBaal = 544, kBaalStairs = 0x22f;
    static constexpr int kTyraelFrames = 650, kCryFrames = 250, kWaveFrames = 100;
    static constexpr int kEndMovie = 7;   // the last portal's cinematic (S->C 0x61 {7}: D2X_OUT)
    struct Congrats { int npc, string, bit; };
    static constexpr std::array<Congrats, 6> kCongrats{ { { 511, 20178, 4 }, { 520, 20177, 5 }, { 513, 20179, 6 }, { 521, 20175, 7 }, { 515, 20180, 8 }, { 512, 20176, 9 } } };
    bool open = true;
    int state = 0, log = 0;
    bool told = false;             // data +0x90
    bool baal_in = false;          // data +0x86
    bool tyrael_heard = false;     // data +0x98
    bool news = false;
    // The mode the next Baal's portal (InitFn 75) / last portal (InitFn 77) starts in: data +0x94 / +0x9c,
    // 1 at the record's alloc (FUN_0058e500), 2 once one's made (FUN_0058e670 / FUN_0058e710).
    int chamber_portal_mode = 1, last_portal_mode = 1;

    // A later player joins (+0xd8, LAB_0058e3f0): done, bit 10.
    static void join_more(QuestBits& quest_bits) { if (quest::bit(quest_bits, kQuest, 0)) quest::set(quest_bits, kQuest, 10); }
    // The player joins: done, bit 10 and the next difficulty.
    bool join(QuestBits& quest_bits);
    // a5q5's chain.
    void opened(QuestBits& quest_bits, bool in_act5);
    // FUN_0058d8b0: the steps marked, for a player in act 5.
    void mark(QuestBits& quest_bits, bool in_act5) const;
    // A level change.
    void enter(QuestBits& quest_bits, int from, int into);
    // Baal into the Chamber (FUN_0058e600).
    void baal_gone_in() { baal_in = true; if (open && log < 3) { log = 3; news = true; } }
    // Baal dead (FUN_0058df20). A player's share (FUN_0058dea0 / FUN_0058dde0):
    // in the Chamber, not done: bits 13 and 0, and true (the next
    // difficulty); else bit 14.
    void killed() { if (!open) return; log = 4; news = true; state = 5; }
    static bool reward(QuestBits& quest_bits, bool in_chamber);
    // Tyrael's talk closes (LAB_0058d870): his portals, once.
    bool talk_closed(int npc) { return npc == kTyrael && !std::exchange(tyrael_heard, true); }
    // Heard: the town's congratulations.
    static void said(QuestBits& quest_bits, int npc, int string);
    // Blocks (0x735800 by 0x735ee4; FUN_0058d9f0).
    static const std::vector<act5_detail::Entry> kBlocks[6];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc) const;
    // The "!": once done, each who's yet to say theirs.
    [[nodiscard]] static bool alert(const QuestBits& quest_bits, int npc);
    // The log: the records' default (+0xe8 none; done at +0xd 4).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
};

}  // namespace d2d::rules
