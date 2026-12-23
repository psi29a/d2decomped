// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A shifted druid's Attack strikes with the to-hit of the skill behind its shape, at Attack's level, not the
// shape's (FUN_005c8980): Werewolf's 50 + 15 a level is 50 % on a level 1 Attack.
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    d2d::test::TestData test;
    static_cast<void>(test.skill(0, "Attack"));
    auto& wolf = test.skill(223, "Wearwolf");
    wolf.srvdofunc = d2d::rules::ServerDoFunction::kShapeShift;
    wolf.aurastate = "wolf";
    wolf.tohit = 50; wolf.levtohit = 15;
    d2d::game::World world(&test.data, -1, -1);
    auto& fight = world.fight;
    fight.skill_level = [](int) { return 20; };
    world.actor->swing_skill = 0;
    assert(fight.swing().ar_pct == 0);
    world.actor->self_states.push_back({ 223, 20, ~0u, 1 });
    assert(fight.swing().ar_pct == 50);
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shape_to_hit: %s\n", error.what());
    return 1;
}
