// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A lineofsight row's start needs the line from its caster to its point (FUN_0056f640, FUN_00645950) from a
// pet's cast too (FUN_005a75c0 -> FUN_0056faf0: a Shadow laying a sentry) and an item's +8 & 2 one
// (ItemCheckStart, FUN_005fda80 0x5fdc15).
// Zero-MPQ regression test using d2d::test::TestData (made-up rows, so it runs in CI).

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

// A sentry from a Shadow and an item's checked start, with and without a wall in the way (FUN_0056f640).
int main() try {
    d2d::test::TestData test;
    test.monster(0, "zombie1");
    test.mon_level(1, 100, 0, 0, 0);
    auto& sentry = test.skill(1, "Sentry");
    sentry.srvdofunc = d2d::rules::ServerDoFunction::kTrap;
    sentry.line_of_sight = 4;                                        // mask 0x804
    auto& attract = test.skill(2, "Attract");
    attract.srvdofunc = d2d::rules::ServerDoFunction::kSelfState;
    attract.aurastate = "attract";
    attract.item_effect = 1;
    attract.line_of_sight = 4;
    test.state("attract");
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    fight.skill_level = [](int) { return 1; };
    fight.skill_base = fight.skill_level;
    world.actor->player.x = 8.1f; world.actor->player.y = 8.1f;       // subtile (40, 40)
    Monster monster;
    monster.type = 0;
    monster.id = 100;
    monster.hit_points = monster.stats.hit_points = 100;
    monster.unit.x = 10.1f; monster.unit.y = 8.1f;                    // subtile (50, 40)
    fight.monsters.push_back(std::move(monster));
    Fight::Pet shadow;
    shadow.monster.id = 7;
    shadow.monster.unit.x = 8.1f; shadow.monster.unit.y = 8.1f;
    shadow.cast = 1;
    shadow.target = 0;
    const auto lay = [&] {
        world.actor->pet_summons.clear();
        fight.shadow_cast(shadow, 1000, Crowd{});
        return world.actor->pet_summons.size();
    };
    const auto item = [&](bool checked) {
        test.data.skills.rows[2].item_check_start = checked;
        return fight.item_cast({ .skill = 2, .level = 1, .target = 0 }, 1000);
    };
    assert(lay() == 1 && item(true));
    for (int row = 0; row < 80; ++row) open.walk[std::size_t(row * 80 + 45)] = 0x04;   // a wall between them
    assert(lay() == 0 && !item(true));
    assert(item(false));                                              // no +8 & 2: no start, no line test
    std::printf("OK: a wall stops a pet's sentry and an item's checked start\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
