// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The rows Maul's and Feral Rage's charges show (FUN_004d9480, rules::stacked_overlay_rows), against game.exe's own
// run (tools/emu/state_charge_overlays_sync.py --cases writes them).
#include <overlays.hpp>

#include <array>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

// Each frozen case against d2d's rule.
int main() try {
    struct Case { int first, last, back, back_last, count, max, front_shown, back_shown; };
    static constexpr Case cases[]{
#include "stacked_overlays_cases.inc"
    };
    int differ = 0;
    for (const auto& sample : cases) {
        const std::array<int, 5> rows{ sample.first, sample.last, sample.back, sample.back_last, -1 };
        const auto shown = stacked_overlay_rows(rows, sample.count, sample.max);
        if (shown != std::array{ sample.front_shown, sample.back_shown }) ++differ;
    }
    if (differ) std::fprintf(stderr, "%d rows differ\n", differ);
    return differ ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
