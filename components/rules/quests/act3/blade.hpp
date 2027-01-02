// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act3.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>

#include <array>
#include <vector>

namespace d2d::rules {

// The Blade of the Old Religion (a3q3.cpp, record 0x11, word 0x13): given
// out once someone reaches the Flayer Jungle (78: state 0 -> 1); Hratli
// (253) tells (571: state 2). The Gidbinn's altar (object 252 "gidbinn
// decoy", InitFn 25 / OperateFn 31; the stand 251, InitFn 39) used: 7 ticks
// on, with a player in its room, a unique fetish pack (fetish11, class
// 0x197; FUN_005b9930) comes; its death (FUN_005b9980) drops the Gidbinn
// ("g33 "). Ormus (255) takes it (587: bit 6; state 5, the chain) and gives
// a rare ring (593: bit 8; item level 21 / 35 / 75); Asheara (252) a free
// mercenary (589: bit 7, FUN_00579180). Both: bits 13 and 0. Bits: 2 told,
// 3 Hratli's told, 4 the Gidbinn found, 5 carried, 9 its first pickup, 14
// others'. The hand-in's party share (FUN_005b91b0) and the guardian's
// marks for everyone are World's.
struct BladeQuest {
    static constexpr int kQuest = 0x13, kHratli = monster_ids::kHratli, kOrmus = monster_ids::kOrmus, kAsheara = monster_ids::kAsheara;
    static constexpr int kHratliTells = 571, kOrmusTakes = 587, kAshearaMerc = 589, kOrmusRing = 593;
    static constexpr int kFlayerJungle = 78, kDocks = 75, kGuardian = 407, kTimerTicks = 7;
    static constexpr const char *kGidbinn = "g33", *kRing = "rin";
    static constexpr std::array<int, 3> kRingLevel{ 21, 35, 75 };
    bool open = true;              // +9
    int state = 0;                 // +0xc: 1 given out, 2 told, 3 under way, 4 carried, 5 handed in
    int log = 0;                   // +0xb
    bool found = false;            // data+0: the Gidbinn dropped
    bool told_pending = false;     // data+1: Hratli's told, marks on the talk's close
    bool spawned = false;          // data+2: the guardians came
    bool used = false;             // data+3: the altar used
    bool stand_done = false;       // data+0x2c 2: the Gidbinn stand's mode (object 251, InitFn 39 FUN_005b9d40)
    bool ormus_took = false;       // data+7: Ormus took the Gidbinn (0x5b92cd)
    bool to_stand = false;         // data+6: Ormus's walk to the stand (his talk's close, 0x5b8cb1)
    int guardian = -1;             // data+0x24: the unique's id
    bool news = false;             // the log sent to each player (FUN_00544300 flag 1, FUN_005b8bf0) since the World last took it
    quest::Players rewarded;         // +0x1c

    // FUN_005b8b20: a player's bits as it stands.
    void mark(QuestBits& quest_bits, bool has_gidbinn) const;
    // A later player's +0xd8 (LAB_005b9680) counts the Gidbinn they carry
    // (data +0x1c, not kept) and clears data +0x20 at the first: a log
    // resend d2d's per-player log has no need of.
    // The player joins (FUN_005b9700).
    void join(QuestBits& quest_bits, bool has_gidbinn);
    // The Golden Bird's done (FUN_005ba7b0 -> FUN_005b9610), as Khalim's Will's chain.
    bool chain();
    // Ormus has the Gidbinn (FUN_005b9130 over the game's players): 14 for one with no part in it.
    static void missed(QuestBits& quest_bits, bool has_gidbinn);
    // A level change (LAB_005b9090).
    void enter(QuestBits& quest_bits, int from, int into, bool has_gidbinn);
    // The altar used in mode 0 (OperateFn 31, FUN_005b9b40; the mode is World's): one with bits
    // 0, 7 or 8 gets the flourish, a shut record (+9) nothing; else the first use starts the
    // 7-tick timer. It doesn't read data +0x2c. Returns whether the timer starts.
    bool use_altar(const QuestBits& quest_bits);
    // The guardian killed (FUN_005b9980): the Gidbinn drops.
    bool killed(int unit_id);
    // The Gidbinn picked up (FUN_005b9520): log 4 (flag 1, 0x5b9581), state 4, log 3 (flag 1, 0x5b95e9),
    // bit 9's flourish once.
    bool picked_up(QuestBits& quest_bits);
    // What `npc` says (FUN_005b8ec0; blocks 0x73fb98, state -> 0x7401b8).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[7];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool has_gidbinn, int player) const;
    // A party member's share of the hand-in (FUN_005b91b0): in act 3, none of
    // bits 0, 6, 7, 8: bit 6 (Ormus's ring and Asheara's mercenary due).
    static void party_credit(QuestBits& quest_bits, bool in_act3);
    // The "!" (FUN_005b8e10).
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, bool has_gidbinn) const;
    // The player heard `string` from `npc` (FUN_005b9240).
    struct Heard { bool takes_gidbinn = false, ring = false, merc = false; };
    Heard said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool has_gidbinn, int player);
    // The talk closed (LAB_005b8c50, set at init: always armed): Hratli's after his 571, log 2 (flag 1,
    // 0x5b8c84), the told marks; Ormus's after he took the Gidbinn (0x5b8ca1): to the stand.
    void talk_closed(QuestBits& quest_bits, int npc, bool has_gidbinn);
    // Ormus at the stand (FUN_005b9cd0): the walk's over; `stand_found` (the
    // stand's id at +0x28 looked up): its mode 1, event 1 on, data +0x2c 2.
    void at_stand(bool stand_found);
    // Its log (FUN_005b8cc0).
    [[nodiscard]] int log_state(const QuestBits& quest_bits, bool has_gidbinn) const;
};

}  // namespace d2d::rules
