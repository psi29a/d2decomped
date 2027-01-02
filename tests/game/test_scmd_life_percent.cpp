// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Another player's life percent in the View (World::view's roster row) is what
// game.exe sends in S->C 0x7f (FUN_0053cdf0's FUN_00621f20):
// tests/scmd_life_percent_cases.inc, tools/emu/scmd_unit_sends.py. Made-up
// data (test_data.hpp).

#include <d2s_items.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

#include "../scmd_life_percent_cases.inc"

using namespace d2d::game;

// The partner's roster percent against FUN_00621f20's rows.
int main() try {
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    World::Player& second = world.add_player();
    world.act_as(*world.players.front());
    for (const auto& row : kLifeRows) {
        second.character.stats.values[d2d::d2s::kLife] = row[0];
        second.character.stats.values[d2d::d2s::kMaxLife] = row[1];
        const auto view = world.view();
        assert(view.roster.size() == 1 && view.roster.front().id == std::uint32_t(second.id));
        assert(view.roster.front().life == row[2]);
    }
    std::printf("OK: %zu life percents as game.exe\n", std::size(kLifeRows));
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
