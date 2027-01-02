// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act5.md.
#pragma once

#include <act5/shared.hpp>
#include <quest.hpp>

#include <array>
#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::rules {

// Rite of Passage (a5q5.cpp, word 0x27, record 0x23, FUN_0058ce30). State:
// 0 shut, 1 open (a5q4's chain), 2 Qual-Kehk told (20153) or the altar
// used, 3 the Arreat Summit, or out of Harrogath at 2; 5 the Ancients dead.
// The altar (object 546, OperateFn 65) has the Ancients speak (20002); that
// heard, the three statues (474..476) go to mode 3 and each, 20 frames on
// (event 7, FUN_0058c0e0), turns into its Ancient (superuniques 0x2d, 0x2b,
// 0x2c). They sleep (their AI, FUN_0058cf90) till then. All three dead: the
// players on the Summit of level 20 / 40 / 60 or more get bits 0 and 13 and
// experience (FUN_0058c5c0), the rest bit 14; the stairs (547, OperateFn 66)
// lead on to the Worldstone Keep. A player dying on the Summit puts them
// back (FUN_005be290 -> FUN_0058c000). Log: 1 told, 2 on the Summit, 3 the
// altar, 13 done.
struct RiteQuest {
    static constexpr int kQuest = 0x27, kQualKehk = act5_detail::kQualKehk, kSummit = 120;
    static constexpr int kTold = 20153, kSpeech = 20002, kAside = 20169, kWakeFrames = 20;
    static constexpr int kAltar = 546, kStairs = 547, kFarewell = 561;
    // The statues (objects) and their Ancients (FUN_0058c0e0: [0x744304] +0xb3a / +0xb36 / +0xb38).
    static constexpr std::array<int, 3> kStatues{ 475, 474, 476 }, kSuperuniques{ 0x2b, 0x2d, 0x2c };
    static constexpr std::array<int, 3> kAncients{ 0x21c, 0x21d, 0x21e };   // ancientbarb1..3
    static constexpr std::array<int, 3> kStatueOf{ 0, 2, 1 };                // each Ancient's statue (kStatues index: its superunique's class)
    // The town's congratulations (FUN_0058c290): their bits 5..9.
    struct Congrats { int npc, string, bit; };
    static constexpr std::array<Congrats, 5> kCongrats{ { { 511, 20167, 5 }, { 520, 20165, 6 }, { 512, 20166, 7 }, { 513, 20168, 8 }, { 515, 20164, 9 } } };
    bool open = true;
    int state = 0, log = 0;
    bool done = false;             // data +0: the three dead
    bool told_heard = false;       // data +1
    bool heard = false, awake = false;   // data +0x10 / +0x11
    int portals = 0;                     // data +0xc: the town portals open on the Summit
    std::array<int, 3> statue_mode{};    // data +0x30: 0, 3 waking, 4 an Ancient, 2 back
    std::array<bool, 3> statue_dead{};   // data +0x3c: its Ancient fell, its statue not back yet
    bool returning = false;              // data +4: the statues' return timer (FUN_0058bd50) runs
    int made = 0, alive = 0;       // data +0x40 / +0x44
    bool fighting = false;         // data +0x48
    bool stairs_open = false;      // data +0x4a
    int altar_mode = 0;            // data +0x4c
    bool news = false;

    static bool level_enough(int clvl, int difficulty) { return clvl >= (difficulty + 1) * 20; }   // (+0x6d + 1) x 20
    // FUN_0058c210: the steps marked, for a player of the level.
    void mark(QuestBits& quest_bits, int clvl, int difficulty) const;
    // The player joins.
    void join(const QuestBits& quest_bits);
    // a5q4's chain (FUN_0058cd30).
    void opened() { if (open && state == 0) state = 1; }
    // A level change.
    void enter(QuestBits& quest_bits, int from, int into, int clvl, int difficulty);
    // Qual-Kehk's talk closes (LAB_0058be80).
    void talk_closed(int npc) { if (npc == kQualKehk && std::exchange(told_heard, false)) { log = 1; news = true; } }
    bool altar(QuestBits& quest_bits);
    // Heard (FUN_0058c290): true when the statues wake (their event 7 due).
    bool said(QuestBits& quest_bits, int npc, int string, int clvl, int difficulty);
    // A statue's event 7: its Ancient's superunique to make (-1 none).
    int statue_wakes(int which);
    // An Ancient fell while they're up: its statue's due back, the return timer on.
    bool ancient_fell(int statue);
    std::array<bool, 3> statues_back();
    // An Ancient died: true when it was the last, the Rite won (state 5, the log 13, the chain); then each
    // player's reward().
    bool ancient_died();
    // A player's share: on the Summit, of the level, not done: bits 13 and 0 and the experience; else bit 14.
    bool reward(QuestBits& quest_bits, bool on_summit, int clvl, int difficulty) const;
    // FUN_0058c5c0: 1.4M / 20M / 40M, at most what the next level takes.
    static constexpr std::array<std::int64_t, 3> kExperience{ 1400000, 20000000, 40000000 };
    // The Rite not won, the Ancients go, the statues and the altar back to
    // mode 0 (FUN_0058c000).
    bool reset();
    // A player died on the Summit (FUN_00580ec0 -> FUN_005350f0 ->
    // FUN_0058d560): with them awake and no portal open, and no other
    // player left there (`others`, LAB_0058d510's count), reset.
    bool died(bool others) { return awake && portals == 0 && !others && reset(); }
    // A town portal opened on the Summit: not won, one more open and reset.
    bool portal_opened();
    // One closed there: the last, heard again, wakes them.
    void portal_closed();
    // The stairs: whether they let the player on.
    [[nodiscard]] bool stairs_pass(const QuestBits& quest_bits) const;
    // Blocks (0x735100 by 0x7357e4; FUN_0058c440).
    static const std::vector<act5_detail::Entry> kBlocks[6];
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc) const;
    // The "!" (FUN_0058ccf0).
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc) const { return npc == kQualKehk && state == 1 && !quest::bit(quest_bits, kQuest, 0); }
    // The log: the records' default (+0xe8 none; done at +0xd 4).
    [[nodiscard]] int log_state(const QuestBits& quest_bits) const { return quest_log(quest_bits, kQuest, state, log, 4); }
};

}  // namespace d2d::rules
