// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A quest record's player list: FUN_00545200 / 00545240 / 00545290 /
// 00545300 run in game.exe on one stream of operations, frozen from
// tools/emu/quest_players.py. Each row checks the answer, the count and
// the ids in order (FNV-1a), so the 32-id cap and the swap-in remove show.

#include <quests.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { int action; std::uint32_t player; int answer; int count; std::uint32_t hash; };

constexpr Case kCases[] = {
#include "quest_players_cases.inc"
};
// The oracle writes 3000 rows (CASES): a cut-short regeneration fails here.
static_assert(std::size(kCases) == 3000);

std::uint32_t fnv(const d2d::rules::quest::Players& list) {
    std::uint32_t value = 0x811c9dc5u;
    for (int index = 0; index < list.count; ++index) {
        const auto word = static_cast<std::uint32_t>(list.ids[static_cast<std::size_t>(index)]);
        for (int shift = 0; shift < 32; shift += 8) value = (value ^ ((word >> shift) & 0xffu)) * 0x01000193u;
    }
    return value;
}

}  // namespace

int main() try {
    d2d::rules::quest::Players list;
    for (const auto& test : kCases) {
        const int player = static_cast<int>(test.player);
        int answer = 0;
        switch (test.action) {
        case 0: list.add(player); break;
        case 1: answer = list.has(player) ? 1 : 0; list.remove(player); break;
        case 2: answer = list.has(player) ? 1 : 0; break;
        default: list.clear(); break;
        }
        if (answer != test.answer || list.count != test.count || fnv(list) != test.hash) {
            std::fprintf(stderr, "action %d id %#x: answer %d count %d, game.exe %d %d\n", test.action, test.player, answer, list.count,
                         test.answer, test.count);
            return 1;
        }
    }
    std::printf("OK: %zu quest list operations match game.exe\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_players: %s\n", error.what());
    return 1;
}
