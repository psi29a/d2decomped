// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A chaser that came over an outdoor edge with the player (Fight::monsters_cross) stays on
// screen: the client has a monster while it stands in one of the player's room's near rooms
// (FUN_00537b50), and those are the act's rooms (FUN_005545c0), the level left's too. As the
// player steps into the Cold Plains, the Blood Moor's monster behind them stands in the Blood
// Moor's room, next door (Level::nearby): World::view keeps it. Made-up levels, one room
// each, no game files.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

// A 60 x 60 tile level at act tile (world_x, 0), one room filling it; no room flags, so the
// near list walks across to Level::nearby's rooms that touch it.
void lay(Level& level, int id, int world_x) {
    level.id = id;
    level.world_x = world_x;
    level.ds1 = d2d::ds1::Map(60, 60, 1, 1);
    level.rooms.resize(1);
    level.rooms[0].x = 0; level.rooms[0].y = 0; level.rooms[0].width = 60; level.rooms[0].height = 60;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.monster(0, "zombie1");
    World world(&test.data, -1, -1);
    Level moor{}, plains{};
    lay(moor, d2d::rules::level_ids::kBloodMoor, 0);
    lay(plains, d2d::rules::level_ids::kColdPlains, 60);
    moor.nearby.push_back({ &plains, 60, 0 });
    plains.nearby.push_back({ &moor, -60, 0 });
    world.level = &moor;
    auto& fight = world.fight;
    fight.enter(&moor);
    auto* actor = world.actor;
    actor->player.x = 61; actor->player.y = 30;              // just past the Blood Moor's east edge
    actor->player.goal_x = actor->target_x = 61; actor->player.goal_y = actor->target_y = 30;
    Monster chaser;
    chaser.type = 0;
    chaser.id = 1;
    chaser.stats.hit_points = chaser.hit_points = 100;
    chaser.unit.x = 57; chaser.unit.y = 30;
    chaser.unit.goal_x = 61; chaser.unit.goal_y = 30;
    fight.monsters.push_back(std::move(chaser));

    world.cross_level();
    assert(world.level == &plains && fight.mon_level == &plains);
    assert(fight.monsters.size() == 1 && float(fight.monsters[0].unit.x) == -3);   // still on the Blood Moor's side
    const auto view = world.view();
    assert(std::ranges::count(view.monsters, 1, &Monster::id) == 1);
    std::puts("OK: a chaser that crossed with the player and stands in the level left's room stays in the view");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monsters_cross_view: %s\n", error.what());
    return 1;
}
