// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A combat shrine's attack rating (FUN_00583840 -> FUN_00583740) and the
// exchange shrines (FUN_00582940, FUN_005829a0) against stock 1.14d's own,
// run by tools/emu/shrine_stats.py. No game data needed at runtime.
#include <shrines.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>
#include <vector>

namespace {
#include "shrine_stats_cases.inc"
}  // namespace

int main() try {
    using namespace d2d::rules;
    for (const auto& [to_hit, dexterity, factor, percent, mastery, potion, armed, share, want] : kRatingCases) {
        const int base = dexterity * 5 - 35 + factor + to_hit;              // Fighter::ar_base (make_fighter)
        const int rating = shrine_rating(base, percent + mastery, factor, potion != 0 && armed != 0);
        const auto boost = shrine_boost({ .code = 7, .arg0 = share, .arg1 = 25 }, rating);
        assert((boost == std::vector<std::pair<int, int>>{ { 19, want }, { 25, 25 } }));
    }
    const auto exchange = [](int code, const auto& row) {
        const auto [have, taken, back, life_add, mana_add] = row;
        std::int64_t life = have, mana = have;
        shrine_recharge({ .code = code, .arg0 = taken, .arg1 = back }, life, 0, mana, 0);
        assert(life == std::int64_t(have) + life_add && mana == std::int64_t(have) + mana_add);
    };
    for (const auto& row : kLifeCases) exchange(4, row);
    for (const auto& row : kManaCases) exchange(5, row);
    std::printf("OK: %zu ratings and %zu exchanges as game.exe's\n", std::size(kRatingCases), std::size(kLifeCases) + std::size(kManaCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shrine_stats: %s\n", error.what());
    return 1;
}
