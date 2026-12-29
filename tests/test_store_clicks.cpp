// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// test-includes: apps/d2d
// The mouse on a store as game.exe's FUN_00491d20 and FUN_00491ad0 take it: a press on the tabs
// (tools/emu/store_tab_click.py), on the buttons (store_button_press.py) and the right button
// (store_right_click.py), each oracle's cases in its .inc.
#include "panels/store_clicks.hpp"

#include <vendor.hpp>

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
    struct ButtonCase { int vendor, button, sound; };
    constexpr ButtonCase button_cases[] = {
#include "store_button_press_cases.inc"
    };
    for (const auto& entry : button_cases) {
        const bool live = d2d::client::store_button_live(d2d::rules::is_repair_vendor(entry.vendor), entry.button);
        if (live == (entry.sound == 1)) continue;
        ++failed;
        std::fprintf(stderr, "vendor %d, button %d: d2d %d, game.exe's sound %d\n", entry.vendor, entry.button, int(live), entry.sound);
    }
    struct RightCase { int mode, place, in_hand, hovered, after, buys; };
    constexpr RightCase right_cases[] = {
#include "store_right_click_cases.inc"
    };
    for (const auto& entry : right_cases) {
        using d2d::client::StoreSpot;
        const auto spot = entry.place == 0 && entry.hovered != 0 ? StoreSpot::kStock : entry.place <= 1 ? StoreSpot::kVendor
                        : entry.place == 2 ? StoreSpot::kBag : StoreSpot::kElsewhere;
        const auto press = d2d::client::store_right_press(entry.mode - 1, spot, entry.in_hand != 0);
        if (press.mode + 1 == entry.after && press.buys == (entry.buys != 0)) continue;
        ++failed;
        std::fprintf(stderr, "mode %d, place %d, in hand %d, hovered %d: d2d mode %d buys %d, game.exe %d %d\n", entry.mode, entry.place, entry.in_hand,
                     entry.hovered, press.mode + 1, int(press.buys), entry.after, entry.buys);
    }
    if (failed) return 1;
    std::printf("ok: %zu tab presses, %zu button presses, %zu right presses\n", std::size(tab_cases), std::size(button_cases), std::size(right_cases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_store_clicks: %s\n", error.what());
    return 1;
}
