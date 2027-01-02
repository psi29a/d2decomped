// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <monster_ids.hpp>
#include <object_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// Tools of the Trade, one game's (a1q3.cpp, the record at FUN_00591f70).
// Quest 3; bits: 0 done (imbued), 1 reward due (the imbue), 2 given,
// 3 out of town / the malus dropped, 6 the malus picked up once, 13
// returned in this game, 14 returned by someone else, 15 closed. The
// malus ('hdm ') drops from its stand, object 108 in the Barracks.
// The carrier count (+0x9c) feeds only a log refresh when the last carrier
// leaves (event 9); d2d's log goes by what each player holds. Its reset
// when the last carrier loses the malus (0x5918d0) hangs off event 6,
// whose wrapper nothing calls (stubs.md). The participant list (FUN_00545200
// on a return) is only ever emptied by leaving.
struct ToolsQuest {
    static constexpr int kQuest = 3, kCharsi = monster_ids::kCharsi, kClvl = 8, kStand = operate_fn::kMalusStand;
    int state = 0;           // +0xc: 0 closed, 1 open, 2 Charsi gave it, 3 out of town, 4 the malus dropped, 5 returned
    int log = 0;             // +0xb
    bool active = true;      // +9: off when the player joins with it done or closed (FUN_00546270)
    bool dropped = false;    // data+1 / +0x98 == 2: the stand's used
    bool given = false, returned = false;   // data[2] / data[3]: the log waits for the talk to close
    bool game_returned = false;             // the game's flag 13 (FUN_00544720(3, 0xd))
    bool carried_in = false;                // data+0xa1: the player joined holding the malus
    int carriers = 0;                       // data+0x9c: the players who joined holding it
    bool news = false;                      // the log sent to each player (FUN_00544300 flag 1, FUN_005912e0) since the World last took it

    // A player's bits for the state (0x591340).
    void mark(QuestBits& quest_bits) const;
    // The player joins (FUN_00591ed0); a first player with it done or
    // closed turns it off for the game (FUN_00546270, FUN_00544410).
    void join(const QuestBits& quest_bits, bool holding = false);
    // A later player joins: holding the malus, with +9 and not returned, a carrier more; the first, the stand
    // used: log 2.
    void join_more(bool holding);
    // The chain reached it: open (Charsi's "!").
    bool open();
    // What `npc` says about it (FUN_005916a0): holding the malus at clvl
    // 8+, block 3 (Charsi's "the malus!"); else the block for the state
    // (0x737630: -1, 0, 1, 2, 3, 4; state 4 skipped). Blocks at 0x737198.
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool holding, int clvl) const;
    // The balloon over `npc`: Charsi, while it's open or the malus comes back at clvl 8+.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, bool holding, int clvl) const;
    // The player heard `string` from `npc`.
    bool said(QuestBits& quest_bits, int npc, int string, bool holding);
    // Another party member's share when the malus comes back: clvl 8+, neither done nor due: bits 13 and 1.
    static void party_credit(QuestBits& quest_bits, int clvl);
    // The talk with `npc` closed.
    void talk_closed(QuestBits& quest_bits, int npc);
    // The player left level `from`: out of town after Charsi gave it.
    // True: every player in the game is marked.
    bool enter(QuestBits& quest_bits, int from);
    // The stand operated (OperateFn 21, FUN_00591ac0). drop: the malus
    // falls from it (FUN_00559a30) and it's used (mode 2); refuse: "I
    // can't" (FUN_00553380) — too low a level, or it's off in this game
    // (the stand goes to mode 2 all the same).
    enum class Stand { none, refuse, drop };
    Stand operate(QuestBits& quest_bits, int clvl);
    // The malus went into the inventory.
    bool picked_up(QuestBits& quest_bits);
    // Charsi imbued an item: done, the reward's used.
    void imbued(QuestBits& quest_bits);
    // The quest log's state.
    [[nodiscard]] int log_state(const QuestBits& quest_bits, bool holding, int clvl) const;
};

}  // namespace d2d::rules
