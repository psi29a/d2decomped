// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What Holy Bolt shows on what it meets (rules::client_holy_touch) against game.exe's own FUN_004cf3c0
// (holy_bolt_hit_cases.inc: tools/emu/holy_bolt_hit.py): whether it goes off, the overlay, the row laid.

#include <missile_hits.hpp>

#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case {
    int par1, par2, overlay, sub, heals, type, bits;   // type -1: it struck nothing
    int returned, shown, row;                          // game.exe's
};

constexpr int kTeethExplode = 204;

}  // namespace

int main() try {
    static constexpr Case kCases[] = {
#include "holy_bolt_hit_cases.inc"
    };
    int differ = 0;
    for (const auto& given : kCases) {
        // With no unit it's a wall it met: it goes off and shows nothing (client_show_hit's `on_unit`).
        const auto touch = given.type < 0 ? d2d::rules::HolyTouch{ .hit = true }
                                          : d2d::rules::client_holy_touch(given.par1, given.par2, given.heals != 0, given.type == 1, (given.bits & 3) != 0, (given.bits & 4) != 0);
        const int shown = touch.heals && given.overlay > 0 ? given.overlay : -1, row = touch.puffs && given.sub >= 0 ? kTeethExplode : -1;
        if (int(touch.hit) == given.returned && shown == given.shown && row == given.row) continue;
        ++differ;
        std::printf("par %d %d overlay %d sub %d heals %d type %d bits %d: game.exe %d %d %d, d2d %d %d %d\n", given.par1, given.par2, given.overlay, given.sub, given.heals, given.type,
                    given.bits, given.returned, given.shown, given.row, int(touch.hit), shown, row);
    }
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_holy_bolt_hit: %s\n", error.what());
    return 1;
}
