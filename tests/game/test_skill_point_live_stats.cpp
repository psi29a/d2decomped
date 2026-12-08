// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A skill point (C->S SkillPoint) checks the skill's stat requirements on the unit's stats as they stand
// when the command runs (FUN_00644920 reads the live stat list): gear taken off by an earlier command in the
// same batch no longer counts, though the frame's panel (update_fighters) still holds it. The passives' and
// states' share comes from the last update. Made-up rows (test_data.hpp); no game data.

#include <character.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    using namespace d2d::d2s;
    d2d::test::TestData test;
    auto& skills = test.data.rules.class_skills[0];
    skills.resize(1);
    skills[0].req_level = 1;
    skills[0].req_stat[kStr] = 30;                         // a modded reqstr

    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    World world(&test.data, -1, -1);
    world.level = &open;
    world.fight.enter(&open);
    auto& hero = *world.actor;
    hero.character.header.cls = 0;
    hero.character.stats.values[kLevel] = 10;
    hero.character.stats.values[kSkillPts] = 1;
    hero.character.stats.values[kStr] = 20;
    hero.character.panel.bonus[kStr] = 10;                 // the frame's panel: a +10 strength item, since taken off
    hero.attributes_not_gear[kStr] = 5;                    // a state's +5, still on

    assert(attribute_totals(hero.character)[kStr] == 30);  // the panel's, a frame old
    assert(world.fight.attribute_totals()[kStr] == 25);    // as it stands: no item, the state
    world.apply(cmd::SkillPoint{ 0 }, 1000);
    assert(hero.character.stats.skills[0] == 0 && hero.character.stats.get(kSkillPts) == 1);
    std::printf("OK: gear off since the frame's update doesn't count for a skill's reqstr\n");

    hero.attributes_not_gear[kStr] = 10;                   // 20 + 10 from states: enough
    world.apply(cmd::SkillPoint{ 0 }, 1000);
    assert(hero.character.stats.skills[0] == 1 && hero.character.stats.get(kSkillPts) == 0);
    std::printf("OK: the states' strength counts\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_skill_point_live_stats: %s\n", error.what());
    return 1;
}
