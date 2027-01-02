// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests.md.
#pragma once

#include <monster_ids.hpp>
#include <quest.hpp>

#include <array>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::rules {

// The Horadric Staff (a2q2.cpp, the record at FUN_0059eb00): quest 10, all
// Cain's (Act 2's, 244) and the items the player carries: the scroll
// (tr1), the shaft (msf), the Cube (box), the amulet (vip), the staff (hst).
// Bits: 0 done (the staff in the orifice: the Seven Tombs'), 1 reward due,
// 3 Cain's read the scroll (or seen any part), 4 / 5 / 6 the amulet /
// shaft / Cube shown, 10 the staff shown, 13 / 14 done here / by others,
// 15 closed. Its log is its own (+0xe8, FUN_0059e630).
// The record counts the amulets, shafts and Cubes it has seen (data+0x24,
// +0x18, +0x20); the log's "lost" state reads the counts, not the player's
// pack. Its chests give a part to each player who wants one (World::operate).
struct HoradricStaffQuest {
    static constexpr int kQuest = 10, kCain = monster_ids::kCainAct2;
    static constexpr int kScrollChest = 40, kShaftChest = 41, kCubeChest = 39;   // OperateFns (objects.txt 355, 356, 354)
    struct Items { bool scroll = false, shaft = false, cube = false, amulet = false, staff = false; };
    bool open = true;              // +9
    quest::Players rewarded;         // in the +0x1c list
    bool shaft_dropped = false;    // data+0x28: the shaft chest gave one
    bool cube_dropped = false;     // data+0x29: the Cube chest gave one
    bool staff_made = false;       // data+0x2a: transmuted (FUN_0059e5c0; the player's bit 11)
    int amulets = 0, shafts = 0, cubes = 0;   // data+0x24, +0x18, +0x20

    // A player joins with these parts (FUN_0059e850, FUN_0059e970).
    void count(const Items& items);
    // A part the altar or a chest dropped (FUN_0059a7e0, FUN_00599cf0, FUN_00599df0).
    void dropped(std::string_view code);
    // The staff transmuted (FUN_0059e5c0).
    void made();

    void join(QuestBits& quest_bits, const Items& items, bool staff_placed);
    // What Cain has to say of what's carried (FUN_00599590): a part not
    // shown yet is news (blocks 0..4), else the last one shown (5..9).
    struct Pick { bool news = false; int block = -1; };
    [[nodiscard]] static Pick pick(const QuestBits& quest_bits, const Items& items);
    // Cain's lines (FUN_00599910): blocks at 0x739918, one each; 0..4
    // greet (kind 0), 5..9 are topics.
    static constexpr std::array<int, 10> kLines{ 335, 336, 337, 338, 339, 339, 335, 336, 337, 338 };
    [[nodiscard]] std::vector<QuestMsg> talk(const QuestBits& quest_bits, int npc, const Items& items, int player) const;
    // Cain's "!": the reward due, or a part to show.
    [[nodiscard]] static bool alert(const QuestBits& quest_bits, int npc, const Items& items);
    // The player heard `string` from Cain.
    bool said(QuestBits& quest_bits, int npc, int string, int player);
    // The log.
    [[nodiscard]] int log_state(const QuestBits& quest_bits, const Items& items, bool altar_used) const;
    // A quest chest opened (OperateFns 40 / 41 / 39.
    [[nodiscard]] std::string chest(int operate_fn, const QuestBits& quest_bits, const Items& items);
};

}  // namespace d2d::rules
