// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of opening.hpp's functions; their notes are in the header.
#include "opening.hpp"

#include <act5/shared.hpp>
#include <quest.hpp>

#include <algorithm>
#include <cstdint>
#include <vector>

namespace d2d::rules {

const std::vector<act5_detail::Entry> Act5Opening::kBlocks[3] = {
    { { 512, 20014, true }, { 513, 20037, true }, { 514, 20053, true }, { 515, 20065, true }, { 520, 20003, true } },
    { { 512, 20014, true }, { 513, 20039, true }, { 514, 20054, true }, { 515, 20067, true }, { 520, 20003, true } },
    { { 512, 20014, true }, { 513, 20038, true }, { 514, 20055, true }, { 515, 20066, true }, { 520, 20003, true } },
};

auto Act5Opening::talk(std::uint64_t intros, int npc, int player_class) -> std::vector<QuestMsg> {
    if (bit_of(npc) < 0 || heard(intros, npc)) return {};
    int first = 7, second = 7;
    if (npc == act5_detail::kMalah) { first = 4; second = 1; }
    if (npc == act5_detail::kNihlathak) { first = 6; second = 2; }
    if (npc == act5_detail::kQualKehk) { first = 5; second = 3; }
    return act5_detail::block_for(kBlocks[player_class == first ? 1 : player_class == second ? 2 : 0], npc);
}

// Heard: true when it was Malah's (a5q1 opens).
auto Act5Opening::said(std::uint64_t& intros, int npc, int string) -> bool {
    const auto is_intro = [&](const auto& block) { return std::ranges::any_of(block, [&](const auto& entry) { return entry.npc == npc && entry.string == string; }); };
    if (bit_of(npc) < 0 || !std::ranges::any_of(kBlocks, is_intro)) return false;
    intros |= std::uint64_t{ 1 } << bit_of(npc);
    return npc == kMalah;
}

auto Act5Opening::bit_of(int npc) -> int {
    switch (npc) {
    case act5_detail::kAnya: return 30;
    case act5_detail::kMalah: return 31;
    case act5_detail::kNihlathak: return 32;
    case act5_detail::kQualKehk: return 33;
    case act5_detail::kCain: return 34;
    default: return -1;
    }
}

}  // namespace d2d::rules
