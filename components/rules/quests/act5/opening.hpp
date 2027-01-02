// SPDX-License-Identifier: GPL-3.0-or-later
// docs/research/re/quests-act5.md.
#pragma once

#include <act5/shared.hpp>
#include <quest.hpp>

#include <cstdint>
#include <vector>

namespace d2d::rules {

// a5q0 (FUN_0058ea50, word 0x2a): the town's introductions, kept in the
// player's intro bits (the save's NPC section; FUN_005723c0 tests,
// FUN_00572360 sets; bit by the 0x732738 table). Until heard (FUN_00586b50):
// Anya and Cain block 0; Malah, Nihlathak and Qual-Kehk block 1 to a
// barbarian / assassin / druid, 2 to a sorceress / necromancer / paladin,
// else 0. Hearing one (FUN_0058e990) sets its bit; Malah's opens a5q1.
// Malah's "!" till hers is heard (FUN_00586c50).
struct Act5Opening {
    static constexpr int kMalah = act5_detail::kMalah;
    static const std::vector<act5_detail::Entry> kBlocks[3];   // 0x732ff8
    // 0x732738's bits: Anya 30, Malah 31, Nihlathak 32, Qual-Kehk 33, Cain 34.
    [[nodiscard]] static int bit_of(int npc);
    [[nodiscard]] static bool heard(std::uint64_t intros, int npc) { return bit_of(npc) >= 0 && (intros >> bit_of(npc) & 1); }
    [[nodiscard]] static std::vector<QuestMsg> talk(std::uint64_t intros, int npc, int player_class);
    // Heard: true when it was Malah's (a5q1 opens).
    static bool said(std::uint64_t& intros, int npc, int string);
    [[nodiscard]] static bool alert(std::uint64_t intros, int npc) { return npc == kMalah && !heard(intros, npc); }
};

}  // namespace d2d::rules
