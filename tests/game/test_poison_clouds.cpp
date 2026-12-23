// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// MonUMod 23, poisonhit (the Maggot Queen, uber Andariel): hook 0 (FUN_005a4350 -> FUN_005a3490) lets off two
// queenpoisonclouds each way at the start of every mode but a get-hit, at the monster's level, whatever its flags.
// Made-up rows (test_data.hpp).

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    test.monster(1, "queen");
    GameData::MissileInfo cloud;
    cloud.name = "queenpoisoncloud"; cloud.range = 25; cloud.vel = 4; cloud.max_vel = 4;
    const auto& row = test.data.missiles.emplace("queenpoisoncloud", std::move(cloud)).first->second;
    Level den;
    den.id = 2;
    den.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    den.walk.assign(6400, 0);
    World world(&test.data, -1, -1);
    world.level = &den;
    auto& fight = world.fight;
    fight.enter(&den);
    fight.mon_level = &den;
    Monster queen;
    queen.type = 1; queen.id = 50; queen.unit.x = 8.1f; queen.unit.y = 8.1f;
    queen.hit_points = queen.stats.hit_points = 500; queen.stats.level = 17;
    queen.mods = { d2d::rules::umod::poisonhit };
    fight.monsters.clear();
    fight.monsters.push_back(std::move(queen));

    std::size_t made = 0;
    const auto clouds_after = [&](const char* mode, unsigned now_ms) {
        set_mode(test.data, fight.monsters[0], mode, now_ms);
        fight.boss_events({}, now_ms);
        const auto clouds = std::size_t(std::ranges::count(fight.pending, &row, &Missile::info));
        return clouds - std::exchange(made, clouds);
    };
    fight.boss_events({}, 1000);
    assert(std::ranges::count(fight.pending, &row, &Missile::info) == 0);
    const auto walking = clouds_after("WL", 1040), struck = clouds_after("GH", 1080), swinging = clouds_after("A1", 1120), dying = clouds_after("DT", 1160), dead = clouds_after("DD", 1200);
    assert(walking == 8 && struck == 0 && swinging == 8 && dying == 8 && dead == 0);
    assert(std::ranges::all_of(fight.pending, [](const Missile& missile) { return missile.level == 17 && missile.owner == 50; }));
    std::puts("OK: eight poison clouds at each mode's start but a get-hit's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_poison_clouds: %s\n", error.what());
    return 1;
}
