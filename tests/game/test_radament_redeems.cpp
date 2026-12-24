// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Radament's death missile (radamentdeath, server do 19, FUN_005b0940): over its last 24 frames the corpses in
// Redemption's range of it are redeemed on that skill's chance, all of them on the last one. Made-up rows (test_data.hpp).

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    auto& type = test.monster(1, "skeleton1");
    type.corpse_sel = true;
    auto& redemption = test.skill(0x7c, "Redemption");
    redemption.name = "Redemption";
    redemption.aura_filter = 0x1102;
    redemption.aurarange = d2d::rules::compile_calc("16", test.data.skills.names);
    redemption.calc[0] = d2d::rules::compile_calc("0", test.data.skills.names);   // never till the last frame
    GameData::MissileInfo row;
    row.name = "radamentdeath"; row.srv_do = 19; row.range = 400;
    auto& soul_row = test.data.missiles["redemption"];
    soul_row.name = "redemption"; soul_row.range = 18;
    Level tomb;
    tomb.id = 60;
    tomb.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    tomb.walk.assign(6400, 0);
    World world(&test.data, -1, -1);
    world.level = &tomb;
    auto& fight = world.fight;
    fight.enter(&tomb);
    fight.mon_level = &tomb;
    fight.monsters.clear();
    for (const float x : { 6.1f, 8.1f, 12.1f }) {                              // 0, 10 and 30 subtiles off
        auto& corpse = fight.monsters.emplace_back();
        corpse.type = 1; corpse.id = int(x); corpse.mode = "DD"; corpse.hit_points = 0;
        corpse.unit.x = x; corpse.unit.y = 6.1f;
    }
    Missile death{ &row, 6.1f, 6.1f, 0, 0, 0, 0, 400 * 40, {} };
    death.visual_only = true;
    death.seed = d2d::rules::Rng{ 5 };
    fight.missiles.push_back(std::move(death));
    const auto used = [&] { return std::pair{ fight.monsters[0].corpse_used && fight.monsters[1].corpse_used, fight.monsters[2].corpse_used }; };
    for (std::uint32_t left = 30; left > 1; --left) fight.radament_redeems((400 - left) * 40);
    assert(used() == std::pair(false, false));
    fight.radament_redeems(399 * 40);
    assert(used() == std::pair(true, false));
    assert(std::ranges::count_if(fight.pending, [](const Missile& soul) { return soul.info->name == "redemption" && soul.visual_only; }) == 2);   // its look on each

    for (auto& corpse : fight.monsters) corpse.corpse_used = false;
    test.data.skills.rows[0x7c].calc[0] = d2d::rules::compile_calc("100", test.data.skills.names);
    fight.radament_redeems(375 * 40);                                             // 25 left
    assert(used() == std::pair(false, false));
    fight.radament_redeems(376 * 40);
    assert(used() == std::pair(true, false));
    std::puts("OK: Radament's death redeems the corpses round him");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_radament_redeems: %s\n", error.what());
    return 1;
}
