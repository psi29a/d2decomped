// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster as a foe of the monsters' side (a converted, confused or revived one's blows and shots: Fight::monster_foe)
// keeps its own elemental resistances: FUN_0057be00 floors a monster's at -100 with no upper cap (only a player's is
// capped at 75 + its max), so an immune one (100 or more) stays immune and 96..99 stay as they are
// (tools/emu/sk_resist.py runs that with game.exe); a player's pet the same (Fight::pet_foe). A fire blow on it lets
// through as much as the monster's own resistance does. No game data (test_data.hpp).

#include <ai/units.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    constexpr int kImmune = 1, kNinetySeven = 2, kLow = 3;
    // Fire, lightning, cold, poison resistances (ResFi..ResPo) on normal.
    test.monster(kImmune, "immune").diff[0].res = { 60, 0, 100, 120, 75, 0 };
    test.monster(kNinetySeven, "ninetyseven").diff[0].res = { 0, 0, 97, 99, 96, 95 };
    test.monster(kLow, "low").diff[0].res = { 0, 0, -150, 0, 0, 0 };   // below the floor (its own row; curses aren't in Monster::target)
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    const auto foe_res = [&](int type) {
        Monster monster;
        monster.type = type; monster.stats.hit_points = monster.hit_points = 100; monster.mode = "NU";
        return fight.monster_foe(monster, 1000).fighter.res;
    };
    const auto immune = foe_res(kImmune), high = foe_res(kNinetySeven), low = foe_res(kLow);
    std::printf("immune %d %d %d %d, high %d %d %d %d, low fire %d\n", immune[0], immune[1], immune[2], immune[3], high[0], high[1], high[2], high[3], low[0]);
    assert(immune[0] == 100 && immune[1] == 120 && immune[2] == 75 && immune[3] == 0);
    assert(high[0] == 97 && high[1] == 99 && high[2] == 96 && high[3] == 95);
    assert(low[0] == -100);                                       // the floor
    // The immune one takes no fire; the 97 one 3 % of it.
    assert(d2d::rules::resisted(1000, immune[0]) == 0 && d2d::rules::resisted(1000, high[0]) == 30);
    // A player's pet (a monster, not a hireling) the same (Fight::pet_foe): fire 100, lightning 97, cold -150, poison 0.
    Fight::Pet pet;
    pet.monster.type = kImmune; pet.monster.stats.hit_points = pet.monster.hit_points = 100; pet.monster.mode = "NU";
    pet.res = { 100, 97, -150, 0 };
    const auto pet_fighter = fight.pet_foe(pet).fighter;
    const auto pet_res = pet_fighter.res;
    std::printf("pet %d %d %d %d, physical %d\n", pet_res[0], pet_res[1], pet_res[2], pet_res[3], pet_fighter.dr_pct);
    assert(pet_res[0] == 100 && pet_res[1] == 97 && pet_res[2] == -100 && pet_res[3] == 0);
    // Its physical: its own ResDm (60 here, over a player's 50 cap) plus a curse's, the same floor.
    assert(pet_fighter.dr_pct == 60);
    pet.buff_stats[d2d::d2s::kDamageResist] = -200;              // a deep curse: the floor
    assert(fight.pet_foe(pet).fighter.dr_pct == -100);
    std::puts("OK: a monster foe and a pet keep their own resistances, -100 the least, no cap below immunity (FUN_0057be00)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_monster_foe_res: %s\n", error.what());
    return 1;
}
