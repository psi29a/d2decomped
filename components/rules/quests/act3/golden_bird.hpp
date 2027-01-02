// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act3.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// The Golden Bird (a3q4.cpp, record 0x12, word 0x14). The first unique or
// superunique placed in act 3 (FUN_005a09e0 -> FUN_00544e80: not an NPC,
// MonStats +0xd & 0x40, nor class 0x197) while the record's armed (data+1,
// +0xc at init) carries the quest (FUN_005bac70); its death (FUN_005bab60)
// drops the jade figurine ("j34 ") unless its killer's done. Cain hears of it
// (527: bit 2), Meshif (264) swaps it for the golden bird ("g34 ", 529), Cain
// on the bird (531: bit 4), Alkor takes the bird (534: bit 1) and brews the
// Potion of Life ("xyz ", 538: bits 0, 13, 5; 2..11 cleared, FUN_0065c3e0):
// drunk with bit 5, +20 max life (0x55e44e: stat 7 0x1400) and bit 5 clears.
// Its count of the figurine and bird carried (data+0x10) only triggers a
// log resend when a joiner brings the first in (its +0xd8, LAB_005ba9e0:
// log 1, 3 with the bird); d2d's log is each player's own. The record's log
// (+0xb, FUN_005ba170's last case) moves at its FUN_00544300 sites: the
// carrier's death, the pickups and the talk's close (LAB_005ba0b0).
struct GoldenBirdQuest {
    static constexpr int kQuest = 0x14, kCain = monster_ids::kCainAct3, kAsheara = monster_ids::kAsheara, kMeshif = monster_ids::kMeshifAct3,
                         kAlkor = monster_ids::kAlkor;
    static constexpr int kCainFigurine = 527, kMeshifSwap = 529, kCainBird = 531, kAlkorTakes = 534, kAlkorPotion = 538;
    static constexpr const char *kFigurine = "j34", *kBird = "g34", *kPotion = "xyz";
    static constexpr int kLifeBonus = 20;
    bool open = true;              // +9; 0x5baa70: its init
    int state = 0;                 // +0xc: 1 figurine, 2 Cain told, 3 the bird, 4 Alkor has it, 5 done
    int log = 0;                   // +0xb
    bool armed = true;             // data+1: the next boss made in act 3 carries it
    bool due = true;               // data+0xc: the figurine's still to drop
    int bound = -1;                // data+4: its carrier's unit id
    int quest_items = 0;           // data+0x10: figurines and birds in the game
    bool figurine_dropped = false;  // data+0x14: this game generated the figurine
    bool item_missing = false;      // data+0x15: the last item left the game
    bool flourished = false;       // bit 6's flourish on the figurine's first pickup
    bool closing = false;          // +0xa8: LAB_005ba0b0 armed (Cain's 527 at state 1, Alkor's 534, Meshif's 529); never cleared
    bool alkor_took = false;       // data+8: Alkor took the bird, log 5 on his talk's close
    bool cain_told = false;        // data+9: Cain's 527, log 2 on his talk's close
    bool cain_bird = false;        // data+0xa: Cain's 531, log 4 on his talk's close
    bool meshif_swapped = false;   // data+0xb: Meshif's bird made, log 3 on his talk's close
    bool news = false;             // the log sent to each player (FUN_00544300 flag 1, FUN_005b9e70) since the World last took it
    quest::Players rewarded;         // +0x1c: given the potion this game

    // True when the remaining players need a quest-log update.
    bool carrier_left(bool has_figurine, bool has_bird);
    bool join_more(bool has_figurine, bool has_bird);

    // The player joins (FUN_005ba870).
    void join(const QuestBits& quest_bits, bool has_bird, bool has_figurine);
    // A boss made in act 3 (FUN_00544e80 -> FUN_005bac70).
    void made(int unit_id);
    // Its carrier died (FUN_005bab60): the figurine drops unless the killer's done; log 1 if none (0x5bac45).
    bool killed(const QuestBits& quest_bits, int unit_id);
    // A quest item picked up (FUN_005ba6a0): the bird, state 3 and log 3 (0x5ba73d); the figurine,
    // log 1 (0x5ba75d), state 1 and bit 6 (act3_find_jade, unit event 0x48, the first time).
    // Returns whether to play the flourish.
    bool picked_up(QuestBits& quest_bits, bool bird);
    // What `npc` says (FUN_005b9ed0; blocks 0x7401d0).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[8];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool has_figurine, bool has_bird, int player) const;
    // The "!" (FUN_005b9d90).
    [[nodiscard]] static bool alert(const QuestBits& quest_bits, int npc, bool has_figurine, bool has_bird);
    // The player heard `string` from `npc` (FUN_005ba320): what changes hands, and what the talk's close logs
    // (data+8 .. +0xb, the hook +0xa8 armed at 0x5ba3aa, 0x5ba4d5, 0x5ba631 and 0x5ba688; not by Cain's 531).
    // `party_bit`: the stage each of the talker's party gets too (party_heard), 0 none.
    struct Heard { bool takes_figurine = false, gives_bird = false, takes_bird = false, gives_potion = false; int party_bit = 0; };
    Heard said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool has_figurine, bool has_bird, int player);
    // A member of the talker's party (FUN_005ba290, data +0x18's bit), wherever they are: with bit 1 Alkor has a potion
    // for them too.
    static void party_heard(QuestBits& quest_bits, int bit);
    // The talk with `npc` closed (LAB_005ba0b0, once armed): Alkor's log 5 (0x5ba0e9); Cain's 2 (0x5ba114),
    // then 4 (0x5ba134); Meshif's 3 (0x5ba15c).
    void talk_closed(int npc);
    // The Potion of Life drunk (0x55e44e): bit 5 clears, +20 max life.
    static bool drink(QuestBits& quest_bits);
    // Its log (FUN_005ba170).
    [[nodiscard]] int log_state(const QuestBits& quest_bits, bool has_figurine, bool has_bird, bool single_player) const;
};

}  // namespace d2d::rules
