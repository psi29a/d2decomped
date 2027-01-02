// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act3.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Lam Esen's Tome (a3q1.cpp, record 0xf, word 0x11): Alkor (254) gives it
// out once someone reaches Lower Kurast (79: state 0 -> 1, LAB_005b7620).
// The tome ("bbb ") lies on its stand in the Ruined Temple (object 193,
// InitFn 23 / OperateFn 28). Bits: 0 done, 1 reward due, 2 told, 3 under
// way, 13 done here, 14 done by others, 15 closed. The reward: 5 stat
// points (FUN_006272b0 stat 4) the moment Alkor takes it.
// The first hand-in's share for the others is World::act3_said's
// (hand_in_credit). The holders' count (data+8) is the game's: the tomes
// out (the stand's, a joiner's) less those handed in. Its log (+0xb) is
// FUN_005b7d70's own, but +0xb gates two of its sends.
struct LamEsenQuest {
    static constexpr int kQuest = 0x11, kAlkor = monster_ids::kAlkor, kInit = 549, kSuccess = 564;
    static constexpr int kLowerKurast = 79, kDocks = 75, kStatPoints = 5;
    static constexpr const char* kTome = "bbb";
    bool open = true;              // +9; 0x5b7e90: its init
    int state = 0;                 // +0xc: 0 not yet, 1 given out, 2 told, 3 under way, 4 tome carried, 5 done
    bool first = true;             // data+0: the first hand-in pays everyone in act 3
    bool stand_taken = false;      // data+0x18 2: the stand's mode (InitFn 23)
    bool held = false;             // data+2: a tome was taken
    int holders = 0;               // data+8: tomes carried
    bool flourish = false;         // data+0xc: Alkor's thanks plays on the talk's close (0x005b76e0)
    int flourish_player = -1;      // data+0x10: the player who handed the tome in (0x005b7860)
    int log = 0;                   // +0xb: the last log FUN_00544300 stored
    bool news = false;             // the log sent to each player (FUN_00544300 flag 1, FUN_005b7340) since the World last took it
    quest::Players rewarded;         // in the record's +0x1c list (FUN_005452c0): handed in this game
    quest::Players holders_list;     // data+0x1c: the players its item events saw take the tome (FUN_00545200 / 0x545240)

    // A later player joins (+0xd8, LAB_005b7bc0): a tome they carry is one
    // more about; the first, with +9 and data +5 (set only when the last
    // carrier leaves, LAB_005b7b80: not ported), resends log 2 (0x5b7c05).
    void join_more(bool has_tome) { if (has_tome) ++holders; }
    // The player joins (FUN_005b7c10): the tome, log 2; bit 3 or 2, log 1.
    void join(QuestBits& quest_bits, QuestBits& game_bits, bool has_tome, int player = -1);
    // A level change (0x005b7620): into Lower Kurast opens it; out of the
    // docks unlists `player` from `rewarded` (FUN_00545310), and at state 2
    // logs 1 unless it is (flag 1, 0x5b76af), moves to state 3, and returns
    // true so every player in the game is marked told (0x5b76ca).
    bool enter(QuestBits& quest_bits, int from, int into, int player = -1);
    // FUN_005b73a0: told, while it's told or under way.
    void told(QuestBits& quest_bits) const;
    // The tome taken from its stand (OperateFn 28, FUN_005b7a60): none for
    // one done (the "done" flourish, unit event 0x23), else it drops there,
    // the stand to mode 2; under way unless it was; log 1 unless it is (flag
    // 0, 0x5b7b71). Returns whether it drops.
    bool take(const QuestBits& quest_bits);
    // The tome into a player's inventory (event 4, FUN_005b7970): with +9 only, log 2 (flag 1, 0x5b79ab),
    // state 4 and the player on the holders list (tools/emu/quest_item_events.py).
    void picked_up(int player) { if (!open) return; log = 2; news = true; quest::state_to(state, 4); holders_list.add(player); }
    // Dropped (event 5, LAB_005b7a00): off the list always; with +9 state 3 and log 1 (flag 1, 0x5b7a4f),
    // whatever it was.
    void dropped(int player) { holders_list.remove(player); if (open) { quest::state_to(state, 3); log = 1; news = true; } }
    // What `npc` says (FUN_005b7400; blocks 0x73ecf0, state -> 0x73f188).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool has_tome, int player) const;
    // Alkor's "!" (FUN_005b72b0): given out and not done or closed, or the tome carried.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, bool has_tome) const;
    // Alkor's talk closes (0x005b76e0): plays unit sound event 0x43 unless
    // the player is a Druid (5) or Assassin (6).
    bool talk_closed(int npc, int player, int player_class);
    // The player heard `string` from `npc` (FUN_005b7740). Alkor's 549: told
    // for every player (0x5b77cb), log 1 (flag 1, 0x5b77c6). His thanks with
    // the tome: it's taken (`takes_tome`), and the first time everyone in act
    // 3 not done gets bits 13, 0, 1, the reward (bit 1 -> 5 stat points),
    // others bit 14; log 0xd (flag 0, 0x5b78c7); rewarded always (0x5b78e0);
    // done here: the game's bit 13, state 5 and chain (0x5b7907..0x5b795a).
    struct Heard { bool takes_tome = false; int stat_points = 0; bool first = false; bool chain = false; bool told_all = false; };
    Heard said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool has_tome, bool in_act3, int player);
    // A player's share of the first hand-in (FUN_005b74e0 over the players,
    // FUN_005b7580, FUN_005b75d0): in act 3 bits 13, 0, 1, then bit 1 pays
    // the stat points and clears; not done: bit 14. The points.
    static int hand_in_credit(QuestBits& quest_bits, bool in_act3);
    // Its log (FUN_005b7d70): hidden till Act 2's last (word 0xf bit 0);
    // done 0xb (0xd here); the tome carried (or by party, 0x5b7d40) 2; under
    // way 1, lost (taken, none carried) 8 in single player (9 else); found
    // 0xc (1 in act 3 with one held).
    [[nodiscard]] int log_state(const QuestBits& quest_bits, bool has_tome, bool single_player, bool in_act3, bool party_has_tome = false) const;
};

}  // namespace d2d::rules
