// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// The Tainted Sun (a2q3.cpp, the record at FUN_0059eea0): quest 11. The
// sun goes out a while after a player first reaches the Lost City or the
// Valley of Snakes; the altar in the Claw Viper Temple's second level
// brings it back. Bits: 0 done, 1 reward due, 2 the dark seen, 3 Drognan
// told, 4 in the temple, 13 took part, 14 done by someone else, 15 closed.
// The altar's share for the other players (its room's, their party's) and
// their amulets are World::operate's.
struct TaintedSunQuest {
    static constexpr int kQuest = 11, kDrognan = monster_ids::kDrognan, kLostCity = level_ids::kLostCity, kValley = level_ids::kValleyOfSnakes;
    static constexpr int kTemple = level_ids::kClawViperTempleLevel2, kAltar = 149;   // objects.txt row (InitFn 20, OperateFn 24)
    static constexpr int kTold = 348, kThanksFirst = 362, kThanksLast = 372;
    bool open = true;   // +9
    int state = 0;      // +0xc: 0 not yet, 1 dark, 2 Drognan told, 3 in the temple, 4 the altar used, 5 done
    int log = 0;        // +0xb
    // The darkness's ticks (FUN_0059edc0): FUN_004bc500(quest seed, 15, 17), 15 + rand(2).
    static constexpr int kDarkLow = 15, kDarkHigh = 17;
    int dark_in = -1;   // data+1: ticks to the darkness (kDarkLow..kDarkHigh - 1), -1 not running
    bool dark = false;  // data+2: the sun's out (FUN_0061c450 .. FUN_0061c4d0)
    bool used = false;  // data+4: the altar's been used (data+8 its mode 2)
    int log_in = 0;     // the altar's timer (10 ticks, LAB_0059a700): log 3; in quest steps
    bool news = false;  // the log sent to each player (FUN_00544300 flag 1, FUN_00599f50) since the World last took it
    quest::Players rewarded;

    // A player's bits for the state (LAB_0059a4f0).
    void mark(QuestBits& quest_bits) const;
    // The sun goes out (FUN_0059a350): log 1, given out, the act's sky
    // dark (each player gets S->C 0x53 {5, 0, 1}, FUN_0059a100). Its log 1
    // is flag 1 (0x59a364): the callers raise news, but for the join's.
    void darken();
    // The player joins; done or closed: shut for the game.
    void join(const QuestBits& quest_bits, QuestBits& game_bits);
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
    // The player went from level `from` to `dest`.
    bool enter(int from, int dest, int player);
    // A quest-clock step (QuestClock). True: every player in the game is marked.
    bool tick(QuestBits& quest_bits);
    // The altar's room comes up: in the temple, dark if not yet; log 2 if none.
    void altar_seen();
    // What `npc` says (FUN_0059a270): blocks at 0x73a188 by the state
    // (0x73a620: -1, 0, 1, 2).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[5];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The "!": the reward due, over the town's people; or Drognan while it's new.
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    // The player heard `string` from `npc`: Drognan's 348 tells it; any thanks (362..372) with the reward due is
    // done.
    void said(QuestBits& quest_bits, QuestBits& game_bits, int npc, int string, int player);
    // The altar used (OperateFn 24, FUN_0059a7e0). `refused`: the player has
    // it (bit 0 / 1) and quest 10's done or carries the Viper Amulet / the
    // staff: "I can't" (voice 0x13). Otherwise once: the sun back (S->C 0x53
    // {2, 0, 0}), state 4, the player's credit (bits 1 and 13, 14 off; the
    // altar's room too, FUN_0059a680), a Viper Amulet for each player
    // without one or the staff or quest 10 done (LAB_0059a770), the game's
    // bit 13, the 10-tick log timer.
    struct Use { bool refused = false, used = false, took_part = false; int amulets = 0; };
    Use use_altar(QuestBits& quest_bits, QuestBits& game_bits, bool has_amulet, bool has_staff);
    // Another player's share of the altar (FUN_0059a680): bits 1 and 13,
    // unless done or closed. True: bit 13.
    static bool credit(QuestBits& quest_bits);
    // After the shares (LAB_00599fe0): bit 14 to one neither done nor due.
    static void missed(QuestBits& quest_bits);
    // Whether a player gets a Viper Amulet from it (LAB_0059a770).
    static bool wants_amulet(const QuestBits& quest_bits, bool has_amulet, bool has_staff) { return !has_amulet && !has_staff && !quest::bit(quest_bits, 10, 0); }
};

}  // namespace d2d::rules
