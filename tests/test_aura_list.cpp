// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// An aura's stat list on the unit it reaches: rules::aura_list against game.exe's FUN_005cedc0 run
// by its own code (tools/emu/aura_list.py writes the cases): each aurastat set in order, a zero or
// a stat id not over 0 skipped, velocitypercent / attackrate no lower than the cold effect, and
// attackrate as other_animrate too.
#include <combat.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::rules;

int main() try {
    struct Case { std::array<int, 6> stats, values; int floor; std::array<int, 14> list; };
    static const Case cases[]{
#include "aura_list_cases.inc"
    };
    int differ = 0;
    for (const auto& sample : cases) {
        auto got = aura_list(sample.stats, sample.values, sample.floor);
        std::ranges::sort(got);
        std::vector<std::pair<int, int>> want;
        for (std::size_t k = 0; k + 1 < sample.list.size() && sample.list[k] >= 0; k += 2) want.emplace_back(sample.list[k], sample.list[k + 1]);
        if (got != want && ++differ <= 5) std::printf("differ: floor %d, %zu stats from game.exe, %zu from d2d\n", sample.floor, want.size(), got.size());
    }
    std::printf("%zu cases, %d differ\n", sizeof(cases) / sizeof(cases[0]), differ);
    assert(differ == 0);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_aura_list: %s\n", error.what());
    return 1;
}
