// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A charge-up's state keeps the level of its first charge: FUN_005d3320 writes
// stat 0x15f only when it makes the list (tools/emu/charge_add.py). The hit that
// adds it is a plain one at the skill's to-hit with the weapon's whole share,
// whatever damage the row has (FUN_005d3490, tools/emu/charge_hit.py). Made-up
// rows (test_data.hpp): no game data.

#include <character.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    test.data.state_names = { "charged" };
    auto& skill = test.skill(1, "Charged");
    skill.aurastate = "charged";
    skill.srvstfunc = d2d::rules::ServerStartFunction::kChargeUp;
    skill.mindam = skill.maxdam = 50;
    skill.srcdam = 32;
    World world(&test.data, -1, -1);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    world.enter(character);
    world.fight.skill_level = [](int) { return 1; };
    const auto swing = world.fight.skill_swing(skill, 25, world.fight.calc_env(), true);
    assert(swing.ed_pct == 0 && swing.flat == 0 && swing.srcdam == 128 && !swing.kick && swing.skill_hi == 0 && swing.conv_type < 0);
    int level = 20;
    world.fight.skill_level = [&level](int) { return level; };
    world.fight.charge(skill, 0);
    level = 25;                                                      // more +skills gear for the second charge
    world.fight.charge(skill, 40);
    assert(world.actor->charges.size() == 1);
    assert(world.actor->charges.front().count == 2 && world.actor->charges.front().level == 20);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_level: %s\n", error.what());
    return 1;
}
