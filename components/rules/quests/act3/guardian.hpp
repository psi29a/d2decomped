// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act3.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>
#include <quest_clock.hpp>

#include <vector>

namespace d2d::rules {

// The Guardian (a3q6.cpp, record 0x14, word 0x16): opened by the Blackened
// Temple's chain (+0xf0, LAB_005bcc60: state 1) or a level past 97 (the
// temples and the Durance; FUN_005bc3c0); Ormus (255) tells (628: state 3, 2
// with Lam Esen's game bit 13, word 0x11; marks on the talk's close). Mephisto's death
// (World::mephisto_died: bits 13, 0, 0xb) and then any of the docks' NPCs'
// report (657..663: block 5, greeting) clears bit 0xb (state 7 when done
// here). A join with it done (bit 0, bit 0xb, or Act 4's word 0x17 bit 0)
// finds Mephisto dead (data+0xc 2: the hellgate open, the bridge up).
struct GuardianQuest {
    static constexpr int kQuest = 0x16, kOrmus = monster_ids::kOrmus, kTells = 628, kReportFirst = 657, kReportLast = 663;
    static constexpr int kDocks = 75, kDuranceOfHate1 = 100, kDuranceOfHate3 = 102;
    bool open = true;              // +9; 0x5bcdc0: its init
    int state = 0;                 // +0xc
    int log = 0;                   // +0xb
    bool dead = false;             // data+0xc 2: Mephisto's dead
    quest::Players rewarded;         // +0x1c
    static constexpr int kLogTicks = 12;   // push 0xc at 0x5bc9d6
    int log_in = 0;                // data +0 set: quest steps to his death's timer (0x5bc720), 0 none
    bool news = false;             // the log sent to each player (FUN_00544300 flag 1, FUN_005bc210) since the World last took it
    bool closing = false;          // +0xa8: LAB_005bc370 armed (opened at state 0), till it fires
    bool told_pending = false;     // data+3: Ormus's 628, log 2 on his talk's close

    // A player's bits (LAB_005bc020, over the players), not done nor bit 0xb: state 2 bit 2, 3 bit 3; 4 by the
    // log (2, 3, 4) bits 4, 5, 6; 5 bits 7, 8, 9.
    void mark(QuestBits& quest_bits) const;

    // Mephisto's death (FUN_005bc8b0): with the record open (+9) and
    // data +0 clear, the 12-tick timer; data +0 1.
    void arm_log() { if (open && log_in == 0) log_in = quest_timer_steps(kLogTicks); }
    // A quest-clock step. The timer (0x5bc720): unless the log is 4, the
    // log 4 sent to each player (FUN_00544300(record, 4, 0, 0x5bc210, 1));
    // data +0 0; returns 1 (once).
    void quest_step();
    // 0x5bc210 (the quest update notifier, word 0x16, message 0x14): the
    // log goes to a player unless done (bit 0 or 15) without 13 / 14.
    static bool told(const QuestBits& quest_bits);

    // The player joins (LAB_005bcc80).
    void join(const QuestBits& quest_bits, QuestBits& game_bits);
    // The Blackened Temple done (its +0xf0 chain, LAB_005bcc60): opened, the talk-close hook armed.
    void chain() { if (state == 0 && open) { state = 1; closing = true; } }
    // A level change (FUN_005bc3c0); `tome_done`: Lam Esen's game bit 13 (word 0x11, 0x5bc45e). Out of the
    // docks, told: log 2 under 3 (flag 0, 0x5bc450); into the Durance 1 at log 0 / 2 log 3 (flag 1, 0x5bc4e2),
    // into its level 3 log 4 unless it is (flag 1, 0x5bc53b). True: everyone's marked (LAB_005bc020).
    bool enter(const QuestBits& quest_bits, int from, int into, bool tome_done);
    // The talk with `npc` closed (LAB_005bc370, once armed): Ormus's after his 628, log 2 (flag 1, 0x5bc39e),
    // the hook off.
    void talk_closed(int npc);
    // Mephisto died (World::mephisto_died).
    void killed(int player) { dead = true; rewarded.add(player); }
    // His death hook (FUN_005bc8b0) moves the record to 6 first, open or not (0x5bc8e5).
    void mephisto_dead() { quest::state_to(state, 6); }
    // The player heard `string` from `npc` (FUN_005bc5a0; `tome_done`: Lam Esen's game bit 13, 0x5bc603).
    void said(QuestBits& quest_bits, int npc, int string, bool tome_done);
    // What `npc` says (FUN_005bc270; blocks 0x740ef8, state -> 0x741518).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[7];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The "!" (FUN_005bbfe0): Ormus while given out, everyone with the report due.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // No log function of its own (+0xe8 0): the records' usual one.
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 6); }
};

}  // namespace d2d::rules
