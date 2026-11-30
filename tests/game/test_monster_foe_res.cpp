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
#include <rules.hpp>
#include <skills.hpp>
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
    // Its magic resistance (ResMa: FUN_0057be00's row 4, stat 0x25) the same, and a monster's magic blow takes it:
    // 95 lets 5 % of a 100-point magic field through.
    {
        test.monster(kNinetySeven, "ninetyseven").diff[0].res[1] = 95;
        Monster struck;
        struck.type = kNinetySeven; struck.stats.hit_points = struck.hit_points = 1000; struck.mode = "NU";
        const auto defender = fight.monster_foe(struck, 1000).fighter;
        assert(defender.res_magic == 95);
        d2d::rules::MonStats attacker;
        attacker.elements[0] = { 4, 100, 100, 100, 0, "A1" };
        d2d::rules::Rng rng{ 1 };
        const auto taken = d2d::rules::monster_blow(defender, 1, d2d::rules::Motion::standing, attacker, false, rng, false, true, true);
        std::printf("magic 95: %d of 100 through\n", taken.element_dealt[4]);
        assert(taken.element_dealt[4] == 5);
    }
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
    // A curse on the struck monster counts whoever strikes it (its stats on the unit: Fight::target_of): fire resist
    // -50 (a Lower Resist row's aurastat 39) on a 75-fire monster, held in fight.monsters.
    constexpr int kLowerResist = 91;
    auto& lower = test.skill(kLowerResist, "Lower Resist");
    lower.aurastat[0] = 39;
    lower.aura_calc[0].code = { { d2d::rules::Calc::Const, -50 } };
    auto& cursed = fight.monsters.emplace_back();
    cursed.type = kImmune; cursed.id = 600; cursed.stats.hit_points = cursed.hit_points = 100; cursed.mode = "NU";
    test.monster(kImmune, "immune").diff[0].res[2] = 75;
    cursed.curse = { kLowerResist, 1, 0xffffffffu };
    const auto cursed_res = fight.monster_foe(fight.monsters.back(), 1000).fighter.res;
    std::printf("cursed fire %d\n", cursed_res[0]);
    assert(cursed_res[0] == 25);
    // A curse ended by the frame (now >= until) counts no more, though monster_states takes it off later that frame.
    fight.monsters.back().curse.until = 1000;
    assert(fight.monster_foe(fight.monsters.back(), 1000).fighter.res[0] == 75);
    // The player's enemy aura over a monster counts too, but not over one on the player's side (a converted one, alignment
    // 2: Conviction's aurafilter has the enemies-only 0x8000): a made-up enemy aura, fire -50, round the player.
    constexpr int kConviction = 123;
    auto& conviction = test.skill(kConviction, "Conviction");
    conviction.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    conviction.aura = true;
    conviction.aurarange.code = { { d2d::rules::Calc::Const, 40 } };
    conviction.aurastat[0] = 39;
    conviction.aura_calc[0].code = { { d2d::rules::Calc::Const, -50 } };
    fight.skill_level = [](int id) { return id == kConviction ? 1 : 0; };
    fight.skill_base = fight.skill_level;
    auto& hero = *world.actor;
    hero.aura = kConviction;
    hero.player.x = hero.player.y = 8;
    fight.monsters.clear();
    for (const int align : { 0, 2 }) {
        auto& close = fight.monsters.emplace_back();
        close.type = kImmune; close.id = 700 + align; close.stats.hit_points = close.hit_points = 100; close.mode = "NU"; close.align = align;
        close.unit.x = 9; close.unit.y = 8;
    }
    const int evil_fire = fight.monster_foe(fight.monsters[0], 1000).fighter.res[0], good_fire = fight.monster_foe(fight.monsters[1], 1000).fighter.res[0];
    std::printf("under the aura: evil fire %d, converted fire %d\n", evil_fire, good_fire);
    assert(evil_fire == 25 && good_fire == 75);
    // Its hover (the client's resists, Monster::res_cut) the same: the cut under the aura on the evil one, none on the
    // converted one.
    constexpr int kConversion = 225;                              // the converted one as the game keeps it: the state
    test.skill(kConversion, "Conversion").auratarget = "conversion";
    fight.monsters[1].states.push_back({ kConversion, 1, 0xffffffffu });
    fight.world(true, 1000, 0.04f, Crowd{});
    std::printf("hover cut: evil %d, converted %d\n", fight.monsters[0].res_cut[2], fight.monsters[1].res_cut[2]);
    assert(fight.monsters[0].res_cut[2] == -50 && fight.monsters[1].res_cut[2] == 0);
    std::puts("OK: a monster foe and a pet keep their own resistances, -100 the least, no cap below immunity, a curse on it and the "
              "player's enemy aura counted, not over one on the player's side (FUN_0057be00)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_monster_foe_res: %s\n", error.what());
    return 1;
}
