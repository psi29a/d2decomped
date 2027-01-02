// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act3.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>

#include <array>
#include <vector>

namespace d2d::rules {

// The Blackened Temple (a3q5.cpp, record 0x13, word 0x15): the Kurast
// Causeway (82) opens it (state 1); Ormus (255) tells (594: state 3, 2 with
// Lam Esen's game bit 13, word 0x11); leaving the docks, 5 (4). The Council in
// Travincal (superuniques 26 / 27 / 29: Ismail, Geleb, Toorc) carry the
// record (FUN_005a49b0 binds 0x13); each death (FUN_005bbc00): the first
// drops Khalim's flail ("qf1 ") for each player in act 3 who needs one, the
// second a Horadric Cube ("box ") for each without; the last: state 6 (7 with
// the orb broken), everyone in act 3 by the killer gets bit 13 and bit 4 (bit
// 0 with Khalim's Will done, FUN_005bae20), the rest bit 14. The compelling
// orb (object 404, OperateFn 53, FUN_005bb980) hit twice with Khalim's Will
// held: word 0x12 bits 0, 13 (Khalim's Will done), the Will gone, bit 0 for
// one with bit 4, the orb broken. Cain (245) hears it (626) with bit 4: done
// (bit 0; Khalim's parts gone once his Will's done). Bits: 2 told, 3 under
// way, 4 the Council dead (Cain's due), 13 / 14 here / others'.
// The Council's drops and credit go over the players (World::act3_kill).
// Its log (+0xb, read by quest_log) moves at its FUN_00544300 sites: Ormus's
// talk's close, the docks, each Council member made (FUN_005bb550), the last
// one's death and Cain's.
struct BlackenedTempleQuest {
    static constexpr int kQuest = 0x15, kOrmus = monster_ids::kOrmus, kCain = monster_ids::kCainAct3, kTells = 594, kDone = 626;
    static constexpr int kCauseway = 82, kDocks = 75;
    static constexpr std::array<int, 3> kCouncil{ 26, 27, 29 };   // SuperUniques rows
    static constexpr const char *kFlail = "qf1", *kCube = "box";
    // 0x5bbeb0: the record as a game starts: open, all else 0.
    bool open = true;              // +9
    int state = 0;                 // +0xc
    int log = 0;                   // +0xb
    int council = 0;               // data+0x34: Council members left, the number made so far at each new one (FUN_005bb550)
    bool flail_dropped = false;    // data+0xd
    bool cube_dropped = false;     // data+0xe
    int orb_hits = 0;              // data+0x38
    // 0x5bbf80: asked for the flail's parts.
    bool orb_broken = false;       // data+0xc
    bool closing = false;          // +0xa8: LAB_005bb0c0 armed (into the Causeway at state 0), till it fires
    bool told_pending = false;     // data+4: Ormus's 594, log 2 on his talk's close
    bool council_seen = false;     // data+5: a Council member made (FUN_005bb550): bit 3 in the marks
    std::vector<int> council_made; // data+0x10 .. +0x30: their unit ids, at most 6
    bool news = false;             // the log sent to each player (FUN_00544300 flag 1, FUN_005baf70) since the World last took it
    quest::Players rewarded;         // +0x1c

    // A player's bits (LAB_005badc0, over the players): told at state 2 / 3, bit 3 once the Council's made.
    void mark(QuestBits& quest_bits) const;

    // The player joins (LAB_005bb480).
    void join(QuestBits& quest_bits, QuestBits& game_bits);
    // A level change (LAB_005bb120); `tome_done`: Lam Esen's game bit 13 (word 0x11, 0x5bb1ce). Out of the
    // docks, told: log 2 under 3 (flag 0, 0x5bb1c0), then 4 / 5. True: everyone's marked (LAB_005badc0).
    bool enter(const QuestBits& quest_bits, int from, int into, bool tome_done);
    // A Council member made (FUN_00545b50 -> FUN_005bb550, `unit_id`): data +5; a new one of up to 6, log 1
    // (state 0 / 1) or 3 unless it is (flag 1, 0x5bb5ec), state 4 / 5. True: everyone's marked (LAB_005badc0).
    bool council_made_one(int unit_id, bool tome_done);
    // The talk with `npc` closed (LAB_005bb0c0, once armed): Ormus's after his 594, log 2 (flag 1, 0x5bb0ee),
    // the hook off. True: everyone's marked (LAB_005badc0).
    bool talk_closed(int npc);
    // A Council member died (FUN_005bbc00). Until both rounds are done each death first recounts who needs
    // what (count_needs: data +0x3c flails, +0x40 Cubes); then the flail round drops one flail for each
    // player counted and is done only if one landed (so with nobody needing one it stays open at every death,
    // and the Cube round never starts); the next death's round drops the Cubes counted and is done; the last
    // is the record's end (state 6, log 4; 7, 0xd with the orb broken), each player's share their own
    // (council_credit).
    struct Death { bool flail_round = false, last = false; int flails = 0, cubes = 0; };
    int flails_wanted = 0, cubes_wanted = 0;   // data +0x3c, +0x40: this death's recount
    void count_needs(int flails, int cubes) { flails_wanted = flails, cubes_wanted = cubes; }
    Death council_died(QuestBits& game_bits);
    [[nodiscard]] static bool wants_flail(bool in_act3, bool khalim_done, bool has_flail_or_will) { return in_act3 && !khalim_done && !has_flail_or_will; }
    [[nodiscard]] static bool wants_cube(bool in_act3, bool has_cube) { return in_act3 && !has_cube; }
    // A player's share of the last death (FUN_005bae20): in act 3 by the
    // killer (its room or one next to it), neither done nor bit 4: bit 13 and
    // bit 0 (Khalim's Will done) or 4; else not done: bit 14. True: bit 13 set.
    static bool council_credit(QuestBits& quest_bits, bool by_kill, bool khalim_done);
    // The orb hit with Khalim's Will held (FUN_005bb980): broken on the second.
    bool hit_orb(QuestBits& quest_bits);
    // The player heard `string` (FUN_005bb210; `tome_done`: Lam Esen's game bit 13, 0x5bb26f). Returns
    // whether Khalim's parts go (Cain's, with his Will done).
    bool said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, bool tome_done, int player);
    // What `npc` says (FUN_005bafd0; blocks 0x7408b8, state -> 0x740ed8).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[7];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The "!" (FUN_005bad60).
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // No log function of its own (+0xe8 0): the records' usual one.
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 6); }
};

}  // namespace d2d::rules
