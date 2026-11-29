// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The player a town NPC looks at on a level's turn (World::look_viewer,
// FUN_004b13a0's local player): the lead when it's on that level, none when
// split levels have it elsewhere; in one shared level, always the lead.
// Made-up data (test_data.hpp): the rule, not the game's numbers.

#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    Level town, moor;
    world.level = &town;
    world.add_player();                                      // a second player: the lead stays players.front()
    assert(world.look_viewer() == &world.lead().player);     // one shared level: here() holds
    world.split_levels = true;
    world.lead().on_level = &moor;
    assert(world.look_viewer() == nullptr);                  // town's turn, the lead on the moor
    world.level = &moor;
    assert(world.look_viewer() == &world.lead().player);
    std::puts("OK: a town NPC looks at the lead on the lead's level only");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_look_viewer: %s\n", error.what());
    return 1;
}
