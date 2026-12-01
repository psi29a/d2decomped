// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A merc's exploding arrow on its plain path (Fight::plain_missile_hits): its hit function 4 (FUN_005b07a0) makes
// HitSubMissile1 on the spot it struck with the arrow's skill and level, the merc's RogueMissile. Made-up rows
// (test_data.hpp): the rule, not the game's numbers.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <memory>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    test.monster(1, "rotter");
    constexpr int kRogueMissile = 336;
    test.skill(kRogueMissile, "RogueMissile");
    auto& arrow_row = test.data.missiles["explodingarrow"];
    arrow_row.name = "explodingarrow"; arrow_row.hit_func = 4; arrow_row.hit_sub = "explodingarrowexp2"; arrow_row.src_damage = 128;
    auto& blast_row = test.data.missiles["explodingarrowexp2"];
    blast_row.name = "explodingarrowexp2"; blast_row.range = 2;
    auto& hireling = test.data.mercs[1];
    hireling.npc.code = "RG";
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    auto& actor = *world.actor;
    actor.player.x = 4; actor.player.y = 4;
    Monster merc;
    merc.hit_points = merc.stats.hit_points = 100;
    merc.unit.x = 5; merc.unit.y = 4;
    actor.merc = std::move(merc);
    actor.merc_npc = &hireling.npc;
    Monster rotter;
    rotter.type = 1; rotter.id = 0x7ffff0;
    rotter.unit.x = 8; rotter.unit.y = 4;
    rotter.hit_points = rotter.stats.hit_points = 100000;
    fight.monsters.push_back(std::move(rotter));
    Missile arrow;
    arrow.info = &test.data.missiles.at("explodingarrow");
    arrow.friendly = true; arrow.caster = actor.id; arrow.by_merc = true; arrow.level = 7;
    arrow.x = 8; arrow.y = 4;
    arrow.struck = std::make_shared<std::vector<int>>();
    fight.pending.clear();
    fight.merc_blow = fight.casting_merc = true;   // as the missile loop sets it for the merc's arrow (tick.cpp)
    (void)fight.plain_missile_hits(arrow, 0, 1100 * 40);
    const auto blasted = std::ranges::find_if(fight.pending, [](const Missile& one) { return one.info && one.info->name == "explodingarrowexp2"; });
    assert(blasted != fight.pending.end() && blasted->skill == kRogueMissile && blasted->level == 7 && blasted->x == arrow.x && blasted->by_merc);
    std::puts("test_merc_exploding_arrow: ok (its blast, RogueMissile's, at the arrow's level)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_exploding_arrow: %s\n", error.what());
    return 1;
}
