// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act4.md.
#pragma once

#include <act4/shared.hpp>
#include <quest.hpp>

#include <array>
#include <utility>
#include <vector>

namespace d2d::rules {

// The Hellforge (a4q3.cpp, word 0x1b, FUN_005b6610). State: 0 shut, 1 open
// (the chain from a4q1, or the soulstone picked up), 2 Cain told (678 / 679),
// 3 in the fortress after, 4 the forge struck thrice (0x125), 5 rewarded
// (680). Hephasto (0x199) drops the hammer; the forge (object 376) takes the
// soulstone, then three blows of the hammer in hand, and drops the gems.
struct HellforgeQuest {
    static constexpr int kQuest = 0x1b, kCain = act4_detail::kCain, kHephasto = 0x199;
    static constexpr int kTold = 678, kGivesStone = 679, kReward = 680, kBlows = 3;
    static constexpr const char* kStone = "mss";
    static constexpr const char* kHammer = "hfh";
    bool open = true;              // +9
    int state = 0;                 // +0xc
    int log = 0;                   // +0xb
    bool stone_given = false;      // data +0x1c
    quest::Players rewarded;         // +0x1c
    int forge_mode = 0;            // data +0: 0 shut, 2 the stone in, 3 struck
    int blows = 0;                 // data +0xc
    bool heard = false;            // data +2: Cain's 678 / 679 heard
    bool news = false;             // the log sent again (FUN_00544300 flag 1)

    void join(const QuestBits& quest_bits, bool stone);
    // a4q1's chain (LAB_005b5f40): 0 → 1.
    void opened() { if (open && state == 0) quest::state_to(state, 1); }
    void hammer_picked(const QuestBits& quest_bits);
    // The forge's InitFn (48, FUN_005b5a20): open, the log 2 unless 2 / 3 / 13, sent.
    void forge_seen() { if (open && log != 13 && log != 2 && log != 3) { log = 2; news = true; } }
    // Cain's talk closes (FUN_005b6440) with 678 / 679 heard: log 4 with
    // the stone given, else 1; sent.
    void talk_closed(int npc) { if (npc == kCain && std::exchange(heard, false)) { log = stone_given ? 4 : 1; news = true; } }
    // The fortress entered.
    void enter(const QuestBits& quest_bits, int into);
    struct Heard { bool gives_stone = false, chain = false; };
    // Heard.
    Heard said(QuestBits& quest_bits, int npc, int string, int player);
    // The forge used (OperateFn 49, FUN_005b5c10).
    struct Struck { bool takes_stone = false, takes_hammer = false, done = false; };
    Struck operate(QuestBits& quest_bits, bool stone, bool hammer_in_hand);
    // The gems (event 7, FUN_005b6710): one a round, rand(7) of the round's
    // table on the quest seed, round 4 first; then, LoD, a rune by difficulty.
    static constexpr std::array<std::array<const char*, 7>, 3> kGems{ { { "gsv", "gsr", "gsb", "gsy", "gsg", "gsw", "sku" },     // round 1 (0x73e5a4)
                                                                        { "gzv", "glr", "glb", "gly", "glg", "glw", "skl" },     // rounds 2, 3 (0x73e588)
                                                                        { "gpv", "gpr", "gpb", "gpy", "gpg", "gpw", "skz" } } }; // round 4 (0x73e56c)
    static constexpr std::array<int, 3> kRuneFirst{ 1, 12, 15 };
    // The forge's event 7 at FrameCnt3 (22: objects.txt 376, +0xe4 >> 8),
    // then a round every 20 frames (+8 rounds, from 4).
    static constexpr int kStrikeFrames = 22, kRoundFrames = 20, kRounds = 4;                          // 0x73e114 / 0x73e514 / 0x73e540: rand(11) on
    // Blocks.
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, bool stone, int player) const;
    // The "!".
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const;
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
};

}  // namespace d2d::rules
