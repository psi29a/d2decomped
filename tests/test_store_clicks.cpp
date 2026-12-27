// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// test-includes: apps/d2d
// The mouse on a store's tabs as game.exe's FUN_00491d20 takes it (tools/emu/store_tab_click.py:
// store_tab_click_cases.inc).
#include "panels/store_clicks.hpp"

#include <array>
#include <cstdio>
#include <exception>
#include <iterator>

int main() try {
    int failed = 0;
    struct TabCase { int open, stocked, x, y, after, sound; };
    constexpr TabCase tab_cases[] = {
#include "store_tab_click_cases.inc"
    };
    for (const auto& entry : tab_cases) {
        const std::array<bool, 4> stocked{ (entry.stocked & 1) != 0, (entry.stocked & 2) != 0, (entry.stocked & 4) != 0, (entry.stocked & 8) != 0 };
        const int after = d2d::client::store_tab_press(entry.open, stocked, entry.x - 80, entry.y - 60);
        if (after == entry.after && (after != entry.open) == (entry.sound == 6)) continue;
        ++failed;
        std::fprintf(stderr, "tab %d open, stock %x, press (%d, %d): d2d %d, game.exe %d\n", entry.open, unsigned(entry.stocked), entry.x, entry.y, after, entry.after);
    }
    if (failed) return 1;
    std::printf("ok: %zu tab presses\n", std::size(tab_cases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_store_clicks: %s\n", error.what());
    return 1;
}
