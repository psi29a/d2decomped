// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act5.md.
#pragma once

#include <act5/shared.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Siege on Harrogath (a5q1.cpp, word 0x23, record 0x1f, FUN_005876e0). State:
// 0 shut, 1 open (Malah's introduction heard, FUN_005723c0(0x201)), 2 Larzuk
// told (20077), 3 the barricades or Harrogath after, 5 rewarded (20090).
// Shenk (superunique 0x2a) dies: those about him get bits 13 and 1, the rest
// 14. Bit 5: Larzuk's reward heard (his socketing then due).
struct SiegeQuest {
    static constexpr int kQuest = 0x23, kLarzuk = act5_detail::kLarzuk, kShenk = 0x2a;
    static constexpr int kTold = 20077, kReward = 20090;
    bool open = true;              // +9
    int state = 0;                 // +0xc
    int log = 0;                   // +0xb
    bool told_heard = false;       // data +8
    bool reward_heard = false;     // data +0x16
    bool news = false;

    // The player joins.
    void join(const QuestBits& quest_bits, bool malah_heard);
    // Malah's introduction heard (a5q0's FUN_0058e990).
    void malah_heard() { if (open && state == 0) state = 1; }
    // Shenk's think, the record open with the log under 2 (FUN_00587900): log 2.
    void shenk_seen() { if (open && log < 2) { log = 2; news = true; } }
    // Larzuk's talk closes: log 1 after 20077, 4 after 20090.
    void talk_closed(int npc);
    // A level change: into the barricades (110..112) at 1 / 2 → 3; out of Harrogath at 2 → 3 (the log 1 if 0).
    // Returns whether the quest state moved and every player in the game is to be marked.
    bool enter(QuestBits& quest_bits, int from, int into);
    // Shenk died: about him (his room or one near it) bits 1 and 13, else 14; the log 3 if under.
    void killed(QuestBits& quest_bits, bool about);
    // Heard: whether the chain (a5q2) opens.
    bool said(QuestBits& quest_bits, int npc, int string);
    // Larzuk's socketing used (FUN_005877c0): done.
    void socketed(QuestBits& quest_bits) { quest::set(quest_bits, kQuest, 0); quest::set(quest_bits, kQuest, 1, false); }
    // Blocks (0x733308 by 0x733928; FUN_00586ff0).
    static const std::vector<act5_detail::Entry> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc) const;
    // The "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // The log.
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const;
};

}  // namespace d2d::rules
