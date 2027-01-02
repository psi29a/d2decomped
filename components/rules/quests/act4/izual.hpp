// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act4.md.
#pragma once

#include <act4/shared.hpp>
#include <quest.hpp>

#include <utility>
#include <vector>

namespace d2d::rules {

// The Fallen Angel (a4q1.cpp, word 0x19, FUN_005b42b0). State (+0xc): 1 open
// (its init), 2 Tyrael told (670), 3 in the fortress after (0x23b), 4 Izual
// dead (0x201), 5 rewarded (676). Bits: 0 done, 1 reward due, 2 / 3 / 4 its
// steps, 5 the ghost heard, 13 in this game, 14 someone else's.
struct IzualQuest {
    static constexpr int kQuest = 0x19, kIzual = 0x100, kGhost = act4_detail::kIzualGhost, kTyrael = act4_detail::kTyrael;
    static constexpr int kTold = 670, kReward = 676, kGhostSpeech = 675, kSkillPoints = 2;
    bool open = true;              // +9
    int state = 1;                 // +0xc
    int log = 0;                   // +0xb
    bool ghost_told = false;       // data +0xc
    bool ghost_due = false;        // data +0x10: Izual's spot kept for his ghost
    bool heard = false;            // data +0x11: Tyrael's 670 heard
    bool news = false;             // the log sent again (FUN_00544300 flag 1)
    quest::Players rewarded;         // +0x1c (FUN_005452c0)
    float spot_x = 0, spot_y = 0;  // data +4 / +8: where he died

    // The player joins.
    void join(const QuestBits& quest_bits);
    // Izual's first think (FUN_005b4390, from his AI): open with the log
    // under 2, log 2 and sent again (FUN_005b3940 -> FUN_00544190: S->C
    // 0x5d, the Quest Log button).
    void greet() { if (open && log < 2) { log = 2; news = true; } }
    // Tyrael's talk closes (LAB_005b41d0) with 670 heard: log 1, sent.
    void talk_closed(int npc) { if (npc == kTyrael && std::exchange(heard, false)) { log = 1; news = true; } }
    // The 3-tick timer after his death (FUN_005b3e60): at state 4, log 3 unless 4 / 13.
    void ghost_timer() { if (state == 4 && log != 4 && log != 13) { log = 3; news = true; } }
    // A player's bits for the state (LAB_005b3860).
    void mark(QuestBits& quest_bits) const;
    // The fortress entered: state 2 → 3.
    void enter(QuestBits& quest_bits, int into);
    // Izual died: state 4; the player's bits 13 and 1 (reward due) unless done or due; his ghost due 3 ticks on.
    void killed(QuestBits& quest_bits, float x, float y);
    // Heard (FUN_005b39a0): the skill points it pays, and whether the chain
    // (the Hellforge) opens.
    struct Heard { int skill_points = 0; bool chain = false; };
    Heard said(QuestBits& quest_bits, int npc, int string, int player);
    // Blocks (0x73d708; FUN_005b3bb0, by state 0x73dba0).
    static const std::vector<act4_detail::Entry> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
};

}  // namespace d2d::rules
