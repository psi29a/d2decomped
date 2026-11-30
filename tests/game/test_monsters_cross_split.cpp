// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stage 9's split levels (World::cross_level, Fight::monsters_cross with movers): a player crossing the Blood
// Moor's edge alone takes the monsters near them into the Cold Plains' list (game.exe's walk from room to room,
// FUN_00554ca0 / FUN_005545c0: a chase goes on over the edge), moved by the offset, to run on that level's turn;
// one that a player staying behind is near too stays with them, and one far off stays. Made-up rows
// (test_data.hpp): the rule, not the game's numbers.

#include <ai/units.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    test.monster(0, "zombie1");
    World world(&test.data, -1, -1);
    Level moor{}, plains{};
    moor.id = d2d::rules::level_ids::kBloodMoor;
    plains.id = d2d::rules::level_ids::kColdPlains;
    moor.ds1 = d2d::ds1::Map(60, 60, 1, 1);
    plains.ds1 = d2d::ds1::Map(60, 60, 1, 1);
    moor.nearby.push_back({ &plains, 60, 0 });
    plains.nearby.push_back({ &moor, -60, 0 });
    world.level = &moor;
    auto& fight = world.fight;
    fight.enter(&moor);
    Character joining;
    joining.name = "Stayer";
    auto& stayer = world.join(joining, true);                // a LAN joiner: travels alone, as the host does
    World::Player& mover = world.lead();
    world.split_levels = true;
    mover.on_level = stayer.on_level = &moor;
    const auto stand = [](World::Player& player, float x, float y) {
        player.player.x = x; player.player.y = y;
        player.player.goal_x = player.target_x = x; player.player.goal_y = player.target_y = y;
    };
    stand(mover, 61, 30);                                    // just past the east edge
    stand(stayer, 20, 30);
    const auto make = [&](int id, float x, float y) {
        auto& monster = fight.monsters.emplace_back();
        monster.type = 0;
        monster.id = id;
        monster.stats.hit_points = monster.hit_points = 100;
        monster.unit.x = x; monster.unit.y = y;
        monster.unit.goal_x = x; monster.unit.goal_y = y;
    };
    make(1, 58, 31);                                         // after the mover alone: comes along
    make(2, 35, 30);                                         // near both: stays with the stayer
    make(3, 5, 30);                                          // far from the mover: stays
    world.act_as(mover);
    world.cross_level();
    assert(mover.on_level == &plains && stayer.on_level == &moor && world.level == &moor);
    const auto& carried = fight.kept[&plains];
    std::printf("carried into the plains: %zu\n", carried.size());
    assert(carried.size() == 1 && carried[0].id == 1 && float(carried[0].unit.x) == -2 && carried[0].alive());
    const auto alive_here = [&](int id) { return std::ranges::any_of(fight.monsters, [&](const Monster& monster) { return monster.id == id && monster.alive() && !monster.gone; }); };
    assert(!alive_here(1) && alive_here(2) && alive_here(3));
    std::puts("OK: a split player crossing alone takes the monsters after them, not those a player staying is near (Fight::monsters_cross)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_monsters_cross_split: %s\n", error.what());
    return 1;
}
