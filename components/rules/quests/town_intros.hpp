// SPDX-License-Identifier: GPL-3.0-or-later
// The towns' introductions in acts 1 to 3: the first time a character talks
// to someone on a difficulty they introduce themselves, once (the save's
// intro bits). Act 5's are Act5Opening's.
#pragma once


#include <monster_ids.hpp>
#include <quest.hpp>

#include <cstdint>
#include <vector>

namespace d2d::rules {

// 0x5985b0: the introductions have no log.
struct TownIntros {
    static constexpr int kWarriv = monster_ids::kWarriv, kAkara = monster_ids::kAkara, kCain = monster_ids::kCainAct3;
    // `intros`: the save's word for the difficulty. Warriv's in act 1 is quest word 0 bit 0 instead.
    [[nodiscard]] static std::vector<QuestMsg> talk(const QuestBits& quest_bits, std::uint64_t intros, int npc, int player_class);
    static void said(QuestBits& quest_bits, std::uint64_t& intros, int npc, int string);
    // The "!": Warriv's and act 3's Cain's till heard, Akara's too unless the Den is done.
    [[nodiscard]] static bool alert(const QuestBits& quest_bits, std::uint64_t intros, int npc);
};

}  // namespace d2d::rules
