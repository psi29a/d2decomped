// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A Blood Golem's share of its master's healing drink (FUN_005c6870): Param6 % of it, to its own full, off what the
// drinker gets. The Den's count (FUN_00547dd0): the evil ones alone. A purse over the level's cap lost whole by a drop
// (FUN_00530ea0). Made-up rows (test_data.hpp).

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <points.hpp>
#include <quests.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

int main() try {
    constexpr int kBloodGolem = 0x122, kClayGolem = 0x121, kSkill = 85;
    d2d::test::TestData test;
    for (const int row : { kBloodGolem, kClayGolem }) test.monster(row, row == kBloodGolem ? "bloodgolem" : "claygolem");
    auto& skill = test.skill(kSkill, "BloodGolem");
    skill.name = "BloodGolem"; skill.pettype = "golem"; skill.par[5] = 25;
    // What the drinker and the golem have of a drink of 100 points.
    const auto drink = [&](int type, int life, std::int64_t healing) {
        World world(&test.data, -1, -1);
        auto& golem = world.actor->pets.emplace_back();
        golem.skill = kSkill;
        golem.monster.type = type;
        golem.monster.stats.hit_points = 200;
        golem.monster.hit_points = life;
        const auto left = world.fight.golem_share(healing);
        return std::pair{ left, golem.monster.hit_points };
    };
    assert(drink(kBloodGolem, 100, 100 << 8) == std::pair(std::int64_t(75) << 8, 125));
    assert(drink(kBloodGolem, 190, 100 << 8) == std::pair(std::int64_t(90) << 8, 200));      // to its full
    assert(drink(kBloodGolem, 200, 100 << 8) == std::pair(std::int64_t(100) << 8, 200));
    assert(drink(kClayGolem, 100, 100 << 8) == std::pair(std::int64_t(100) << 8, 100));
    assert(drink(kBloodGolem, 10, 0) == std::pair(std::int64_t(0), 200));
    std::puts("OK: a Blood Golem's share of a drink");

    assert(d2d::rules::purse_after(9999, 1) == 9999 && d2d::rules::purse_after(10000, 1) == 10000 && d2d::rules::purse_after(24995, 1) == 0
           && d2d::rules::purse_after(-1, 9) == 0);

    Level cave;
    cave.id = d2d::rules::DenQuest::kDen;
    cave.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    const auto cleared = [&](int others_side) {                        // one left, on `others_side`; an evil one just killed
        World world(&test.data, -1, -1);
        world.level = &cave;
        world.fight.mon_level = &cave;
        auto& state = world.fight.spawning.levels[&cave];
        state.rooms_up.assign(1, true);
        world.fight.monsters.clear();
        auto& other = world.fight.monsters.emplace_back();
        other.type = kClayGolem; other.hit_points = 5; other.align = others_side;
        world.den.state = 3;
        world.fight.kills.push_back({ .type = kClayGolem, .x = 0, .y = 0, .level = 1, .killer = world.lead().id });
        world.den_count(1000);
        return world.den.state == 4;
    };
    const bool converted = cleared(2), evil = cleared(0);
    assert(converted && !evil);
    std::puts("OK: the Den counts the evil ones");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_golem_drinks: %s\n", error.what());
    return 1;
}
