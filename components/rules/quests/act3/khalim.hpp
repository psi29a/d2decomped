// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act3.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>

#include <optional>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::rules {

// Khalim's Will (a3q2.cpp, record 0x10, word 0x12): Cain's (245) all. The
// Great Marsh (77) opens it (state 1); Cain tells (543: state 2, bit 2). The
// parts: Khalim's eye ("qey "), brain ("qbr "), heart ("qhr ") from three
// chests (objects 407 / 406 / 405, OperateFns 58 / 59 / 57: gold, the part,
// a chest's drops) and his flail ("qf1 ") from the Council (a3q5's); the
// Cube makes his Will ("qf2 ", FUN_005b86e0). Shown to Cain each sets a bit
// (545 eye 3, 546 brain 4, 544 heart 6, 547 flail 5, 548 the Will 7). The
// Will breaks the compelling orb (a3q5's): bit 0. The sewers' stairs
// (object 366, InitFn 41 / OperateFn 44) open by the lever (367, InitFn 42
// / OperateFn 45, FUN_005b8530): mode 2 (data+8) lets the way down to
// sewers 2 be taken (FUN_0059d9d0 -> FUN_005550b0).
struct KhalimQuest {
    static constexpr int kQuest = 0x12, kCain = monster_ids::kCainAct3, kGreatMarsh = 77;
    static constexpr int kTells = 543, kHeart = 544, kEye = 545, kBrain = 546, kFlail = 547, kWill = 548;
    static constexpr const char *kEyeCode = "qey", *kBrainCode = "qbr", *kHeartCode = "qhr", *kFlailCode = "qf1", *kWillCode = "qf2";
    struct Parts { bool eye = false, brain = false, heart = false, flail = false, will = false; };   // 0x5bda30: its init
    bool open = true;              // +9
    int state = 0;                 // +0xc: 1 given out, 2 told
    int log = 1;                   // +0xb (0x5bda30)
    bool told_pending = false;     // data+1
    bool stairs_open = false;      // data+8 2: the sewers' stairs

    // The player joins (LAB_005b8470).
    void join(const QuestBits& quest_bits, const Parts& parts);
    // The Golden Bird's done (FUN_005ba7b0 -> LAB_005b8150): given out without the Great Marsh. False: done or shut.
    bool chain();
    // A level change (LAB_005b7ff0): into the Great Marsh, given out.
    void enter(int into) { if (into == kGreatMarsh && open && state < 3) quest::state_to(state, 1); }
    // The player heard `string` from Cain (FUN_005b8060).
    void said(QuestBits& quest_bits, int npc, int string);
    // What Cain says (FUN_005bd630; blocks 0x73f1a0: 0..5 his greetings on
    // the quest and each part, 6..11 the same as topics).
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, const Parts& parts, bool orb_whole) const;
    // Cain's "!" (FUN_005bd500).
    [[nodiscard]] bool alert(const QuestBits& quest_bits, int npc, const Parts& parts, bool orb_whole) const;
    bool news = false;             // a log to send (FUN_00544300 flag 1: World::act3_update)
    // The talk closed (LAB_005b8020): after 543 (data +1), the log 1 sent through FUN_005b7f90's filter
    // (0x5b804b; rules::quest_log_goes_to's 0x12 case).
    void talk_closed(int npc) { if (npc == kCain && std::exchange(told_pending, false)) { log = 1; news = true; } }
    // Returns an item event's direct 0x5d state byte, or none when it sends nothing.
    [[nodiscard]] std::optional<int> pickup_log_state(QuestBits const& quest_bits, std::string_view code, const Parts& parts);
    // The lever pulled (FUN_005b8530): the stairs open.
    bool pull_lever();
    // Its log (FUN_005bd850).
    [[nodiscard]] int log_state(const QuestBits& quest_bits, const Parts& parts, bool orb_smashed) const;
};

}  // namespace d2d::rules
