// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster's critical hit marks the record's hit class with 0x10 when it carries no other layer (FUN_00554650), else the
// struck unit wears Overlay.txt's doubledamage1 (FUN_005a5560): on a player's side, and on a monster a pet strikes.

#include "../test_data.hpp"

#include <ai/units.hpp>
#include <combat.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <overlays.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

int main() try {
    const auto struck_as = [](int hit_class, bool crit) {
        Foe foe;
        foe.blows.emplace_back();
        foe.struck_by(hit_class, crit);
        assert(foe.blows.back().hit_class == foe.hit_class);
        return std::pair{ foe.hit_class, foe.flashed };
    };
    assert(struck_as(1, false) == std::pair(1, -1));
    assert(struck_as(1, true) == std::pair(0x11, -1));
    assert(struck_as(0x21, true) == std::pair(0x21, d2d::rules::kDoubleDamage));

    d2d::test::TestData made;
    made.monster(0, "fallen");
    Level field;
    field.id = d2d::rules::level_ids::kBloodMoor;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(80 * 80, 0);
    World world(&made.data, 5, 5);
    world.level = &field;
    auto& fight = world.fight;
    fight.enter(&field);
    fight.monsters.clear();
    auto& monster = fight.monsters.emplace_back();
    monster.type = 0; monster.id = 90;
    monster.hit_points = monster.stats.hit_points = 1000;
    monster.set_life_fine(1000 << 8);
    const auto flashes = [&] { return std::ranges::count(monster.one_shots, d2d::rules::kDoubleDamage, &d2d::rules::OneShot::row); };
    d2d::rules::Blow blow{ .hit = true, .monster_crit = true, .damage = 1 };
    blow.hit_class = 1;
    const bool landed = fight.land(0, blow, false, 1000, 77);
    assert(landed && monster.hit_class == 0x11 && flashes() == 0);
    blow.hit_class = 0x21;
    const bool again = fight.land(0, blow, false, 1040, 77);
    assert(again && monster.hit_class == 0x21 && flashes() == 1);
    std::puts("OK: a critical hit's mark");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_crit_mark: %s\n", error.what());
    return 1;
}
