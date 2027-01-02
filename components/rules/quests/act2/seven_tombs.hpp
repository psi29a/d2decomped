// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <array>
#include <utility>
#include <vector>

namespace d2d::rules {

// The Seven Tombs (a2q6.cpp, the record at FUN_0059d5b0): quest 14. Open
// on the chain (Radament's done, the Arcane Sanctuary opened); the true
// tomb (the act's boss tomb, act +0x94) and the Canyon move it on; the
// staff in the orifice (OperateFn 25) finishes the Horadric Staff and
// opens the way down to Duriel (object 100); his death, Tyrael's 302 (a
// town portal; Act 3 opened), Jerhyn's 442, the town's lines (444..452:
// bits 6..11), Meshif's 450: done. Bits: 0 done, 2 under way, 3 Tyrael's
// heard, 4 Jerhyn's reward heard, 5 at Duriel's death, 6..11 the town's
// lines heard, 13 took part, 14 by others, 15 closed. Its log is its own
// (+0xe8, FUN_0059ca50).
// Duriel's death marks each player in the Lair (World::act2_kill). The
// orifice's panel (the staff dragged in: C->S 0x44) is skipped — using it
// with the staff places it; the log override (data+0x10 / +0x14) isn't
// traced; Tyrael's prison (data+0x2c) isn't opened.
struct SevenTombsQuest {
    static constexpr int kQuest = 14, kJerhyn = monster_ids::kJerhyn, kTyrael = monster_ids::kTyrael, kMeshif = monster_ids::kMeshif;
    static constexpr int kLair = level_ids::kDurielsLair, kCanyon = level_ids::kCanyonOfTheMagi, kDuriel = monster_ids::kDuriel;
    static constexpr int kStart = 430, kReward = 442, kTyraelLine = 302, kMeshifLine = 450;
    bool open = true;
    int state = 0;             // +0xc: 1 open, 2 the true tomb / the Canyon, 3 Duriel dead, 4 Tyrael spoke, 5 rewarded
    int log = 0;
    int true_tomb = 0;         // data+0x34
    bool duriel_dead = false;  // data+1
    bool tyrael_talks = false; // data+0x18 2
    bool tyrael_portal = false;   // data+0xf
    bool tyrael_done = false;     // data+0x3d: joined done (0x59d5a4), so he goes at his first think (FUN_0059df50)
    bool tyrael_gone = false;     // Tyrael has left the Lair (his NpcStationary think, FUN_005e73a0)
    bool jerhyn_pending = false, reward_pending = false, tyrael_pending = false;   // data+8, +10, +9
    bool staff_placed = false; // data+0xd: placed, the way down not open yet
    bool lair_open = false;    // data+0xb
    bool later = false;        // data+0xc: placed in an earlier game
    bool timer_started = false;   // data+3
    int open_in = -1;          // the orifice's timer (FUN_0059d870)
    int log_in = 0;            // Duriel's death's 8-tick timer (LAB_0059cee0), in quest steps
    bool news = false;         // the log sent to each player (FUN_00544300 flag 1, FUN_0059c650) since the World last took it
    quest::Players rewarded;
    void mark(QuestBits& quest_bits) const {    // FUN_0059c6c0
        if (!quest::bit(quest_bits, kQuest, 0) && state > 1) quest::set(quest_bits, kQuest, 2);
    }
    bool chain() { if (state == 0 && open) quest::state_to(state, 1); return true; }   // FUN_0059d450, on to +0x10's
    // A later player joins (+0xd8, LAB_0059d4d0): their word 10 bit 9 cleared.
    static void join_more(QuestBits& quest_bits) { quest::set(quest_bits, 10, 9, false); }
    void join(QuestBits& quest_bits);
    // The log.
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const;
    // The player went from `from` to `dest`: levels 40..74.
    void enter(QuestBits& quest_bits, int from, int dest, int player);
    // FUN_0059c3c0.
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[7];
    // The town's first lines after Tyrael, by the bit each sets.
    static constexpr std::array<std::pair<int, int>, 6> kTownLines{ { { 176, 6 }, { 175, 7 }, { 177, 8 }, { 202, 9 }, { 244, 10 }, { 178, 11 } } };
    // `arcane_done`: the game's quest 12 bit 13 (Drognan stays quiet in block 1).
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool arcane_done, int player) const;
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // What hearing `string` from `npc` does (FUN_0059cb20).
    struct Heard { bool town_portal = false, act3 = false, take_staff = false; };
    Heard said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool in_lair, int player);
    // The talk with `npc` closed. True: every player in the game is marked.
    bool talk_closed(QuestBits& quest_bits, int npc);
    // Duriel died.
    void duriel_died(QuestBits& quest_bits, bool by_him);
    // The way down's timer (FUN_0059dd80): (Range - 75) / 20 ticks of
    // Missiles.txt row 338 horadricstaff (+0x96; Range 440: 18), so the
    // hole opens some 75 frames before the staff's missile is done.
    static constexpr int staff_ticks(int horadricstaff_range) { return (horadricstaff_range - 75) / 20; }
    // The staff into the orifice.
    void staff_in(QuestBits& quest_bits, int ticks);
    // The orifice's room comes up.
    bool orifice_seen();
    // A quest-clock step.
    bool tick();
};

}  // namespace d2d::rules
