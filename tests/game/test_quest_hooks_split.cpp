// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stage 9's split levels: a player leaving alone (World::go_alone) runs the quests' level-change hooks with their
// own destination, not the level the host's screen shows. A joiner paid by Qual-Kehk (a5q2's list, record +0x1c)
// who takes the Frigid Highlands' waypoint from Harrogath stays on it (FUN_00588200's Highlands/Plateau branch)
// while the host stays in town; leaving for the Bloody Foothills takes them off. A quest's "mark every player"
// (FUN_005537d0: the game's whole player table) reaches the mover too: a joiner opening the Forgotten Tower
// alone (FUN_00595010, state 0 -> 2) gets bit 2. Made-up rows (test_data.hpp).

#include <act1/tower.hpp>
#include <act5/rescue.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    World world(&test.data, -1, -1);
    Level town{}, highlands{}, foothills{};
    town.id = d2d::rules::level_ids::kHarrogath;
    highlands.id = d2d::rules::level_ids::kFrigidHighlands;
    foothills.id = d2d::rules::level_ids::kBloodyFoothills;
    for (Level* level : { &town, &highlands, &foothills }) level->ds1 = d2d::ds1::Map(20, 20, 1, 1);
    world.level = &town;
    world.fight.enter(&town);
    Character joining;
    joining.name = "Paid";
    auto& joiner = world.join(joining, true);                // a LAN joiner: travels alone
    world.split_levels = true;
    world.lead().on_level = joiner.on_level = &town;
    world.rescue.open = true;
    world.rescue.paid.add(joiner.id);

    world.act_as(joiner);
    world.go_alone(&highlands, 5, 5, "waypoint");
    assert(joiner.on_level == &highlands && world.level == &town);
    assert(world.rescue.paid.has(joiner.id));
    std::puts("OK: to the Highlands alone, the host in town: still paid");

    joiner.on_level = &town;
    world.act_as(joiner);
    world.go_alone(&foothills, 5, 5, "walk");
    assert(!world.rescue.paid.has(joiner.id));
    std::puts("OK: to the Foothills: off the paid list");

    Level marsh{}, tower{};
    marsh.id = d2d::rules::level_ids::kBlackMarsh;
    tower.id = d2d::rules::level_ids::kForgottenTower;
    for (Level* level : { &marsh, &tower }) level->ds1 = d2d::ds1::Map(20, 20, 1, 1);
    joiner.on_level = &marsh;
    world.act_as(joiner);
    world.go_alone(&tower, 5, 5, "walk");
    assert(world.tower.state == 2 && world.actor == &joiner);
    assert(d2d::rules::quest::bit(world.quests(), d2d::rules::TowerQuest::kQuest, 2));
    std::puts("OK: the Tower opened alone: the mover marked");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_quest_hooks_split: %s\n", error.what());
    return 1;
}
