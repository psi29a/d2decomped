// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <level_ids.hpp>
#include <quest.hpp>

#include <vector>

namespace d2d::rules {

// The Forgotten Tower, one game's (a1q5.cpp, the record at FUN_00595920).
// Quest 5; bits: 0 done (set at the kill: no reward talk), 2..6 progress,
// 13 took part, 14 not there.
// The kill's passes over the players are World::countess_died's (the
// cellar-5 list's pass, FUN_00594dd0, never fires: the first set bit 0).
// A record the first join closed (+9 clear: World::closed_at_join) has the
// tome start in mode 3 (InitFn 4, FUN_00595a00: World::act1_enter).
struct TowerQuest {
    static constexpr int kQuest = 5, kTower = level_ids::kForgottenTower, kCellar = level_ids::kTowerCellarLevel5, kCountess = 6, kTome = 127;   // kCountess: SuperUniques row
    // Her treasure's spawner (Missiles.txt towerchestspawner: Range,
    // Param1, Param2, Param3; LevRange 1 at the level FUN_005954f0 makes
    // it with, 1: kTreasureLife frames).
    static constexpr int kTreasureFrames = 400, kTreasureOpen = 150, kTreasureEvery = 2, kTreasureRadius = 5, kTreasureLife = kTreasureFrames + 1;
    int state = 0;      // +0xc: 0 init, 2 started, 3 cellar / out of town, 5 Countess dead (1 and 4 unused)
    int log = 0;        // +0xb
    int log_in = 0;     // quest steps to the kill's timer (0x5954c0, 7), 0 not running
    bool active = true; // +9: off when the first join has it done or closed (FUN_00544410)
    quest::Players told;   // list A (data+0x00): had their success talk
    quest::Players due;    // list B (data+0x34): killed her in cellar 5, the success talk due
    bool dead = false;  // d+0x118: rec+0xc0 is gone
    bool treasure = false;   // d+0x119: her treasure's spawners made
    std::vector<int> chests;   // d+0x68 (count +0x88): cellar 5's chests (npc indices) as their rooms came up, at most 8
    bool first_talk = false;   // d+0x11a
    bool tome_early = false;   // d+0x11b: the tome read while log == 0
    bool news = false;         // the log sent to each player (FUN_00544300 flag 1) since the World last took it

    // A player's bits for the state (LAB_00594890; 0x59494c by log).
    void mark(QuestBits& quest_bits) const;
    // The player joins.
    void join(const QuestBits& quest_bits);
    // The chain reached it (+0xf0, FUN_00595240). True: it passes on to
    // quest 3's (+0x10).
    [[nodiscard]] bool chain() const { return state == 5 || !active; }
    // The quest log's state (+0xd 4).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
    // A quest-clock step (QuestClock): the kill's timer sets the log to 13.
    void tick();
    // Whether a player is sent the log (FUN_00594830): not one done (bit 0; unlike the other act 1 records',
    // bit 15 isn't read) without bit 13 or 14.
    static bool log_goes_to(const QuestBits& quest_bits);
    // The Moldy Tome read, then its message 127 heard.
    // True: the log moved, so every player in the game is marked.
    bool read_tome(QuestBits& quest_bits, int player);
    // What `npc` says about it (FUN_00594c50): blocks at 0x737ed8 by the
    // state (0x7382ac: -1, -1, 0, 1, 2, 3, -1).
    struct E { int npc, string; bool greet; };
    static const std::vector<E> kBlocks[4];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, int player) const;
    // The balloon over `npc`: the success talk's due, not with Warriv or Gheed.
    [[nodiscard]] bool alert(const QuestBits&, int npc, int player) const;
    // The player heard `string` from `npc` (FUN_00594960). True: the first
    // success talk after the kill — the chain opens (rec+0xf0, FUN_00595240
    // → quest 3's).
    bool said(QuestBits& quest_bits, int npc, int string, int player);
    // The player went from level `from` to `dest`.
    bool enter(const QuestBits& quest_bits, int from, int dest, int player);
    // The Countess died.
    bool killed(QuestBits& quest_bits, bool in_cellar, int player);
};

}  // namespace d2d::rules
