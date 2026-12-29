// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Which picture an item shows in the inventory and on the ground
// (rules/items/item_art.hpp) against stock 1.14d's FUN_004dabc0, run by
// tools/emu/item_art.py. No game data needed.
#include <item_art.hpp>
#include <rules.hpp>

#include <cstdio>
#include <exception>
#include <iterator>
#include <string_view>

namespace {

struct Case {
    int mode, quality, identified, row, own, set_base, unique_base, variant;
    int picked;
};

constexpr Case kCases[] = {
#include "item_art_cases.inc"
};

constexpr int kInventory = 4;
constexpr std::string_view kNames[] = { "base", "set", "unique", "own", "variant" };

}  // namespace

int main() try {
    int bad = 0;
    for (const auto& one : kCases) {
        d2d::rules::ItemInfo info;
        info.invfile = info.flippy = kNames[0];
        if (one.set_base) info.set_invfile = kNames[1];
        if (one.unique_base) info.unique_invfile = kNames[2];
        // Only a set item or a unique with a row has a picture of its own: the caller looks it up.
        const bool special = one.quality == 5 || (one.quality == 7 && one.row >= 0);
        const std::string_view own = one.own && special ? kNames[3] : std::string_view{};
        const auto picked = one.mode == kInventory
            ? d2d::rules::inventory_art(info, one.quality, one.identified != 0, one.row, own, one.variant ? kNames[4] : std::string_view{})
            : d2d::rules::ground_art(info, own);
        if (picked != kNames[one.picked] && ++bad <= 10)
            std::printf("FAIL mode %d quality %d identified %d row %d own %d: %.*s, game.exe %s\n", one.mode, one.quality, one.identified,
                        one.row, one.own, int(picked.size()), picked.data(), kNames[one.picked].data());
    }
    std::printf("%zu item pictures, %d wrong\n", std::size(kCases), bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_art: %s\n", error.what());
    return 1;
}
