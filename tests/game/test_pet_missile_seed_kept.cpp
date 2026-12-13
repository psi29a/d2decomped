// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_0057d9b0 rolls to-hit on whatever unit pointer it's given, dead or
// not: a pet's corpse still has its own seed (+0x20/+0x24) in game.exe
// past its DT's end. Fight::pets_turn stamps that seed onto any in-flight
// missile the pet owns before dropping it (missile_flight.hpp "an owner
// d2d has dropped"), sharing one retained seed across a pet's missiles
// the way its one unit would — both kinds: a revived pet's shot
// (Missile::owner) and a Shadow's bow Attack (Missile::striker). No game
// data.
#include <ai/units.hpp>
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
    d2d::test::TestData fixture;
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    field.walk.assign(std::size_t(8 * 5) * std::size_t(8 * 5), 0);
    field.rooms.push_back({ .x = 0, .y = 0, .width = 8, .height = 8 });
    World world(&fixture.data, -1, -1);
    world.level = &field;
    world.fight.mon_level = &field;
    auto& hero = *world.actor;
    auto& pet = hero.pets.emplace_back();
    pet.where = &field;
    pet.monster.type = -1;                        // short-circuits Fight::blast_due before any table lookup
    pet.monster.id = 42;
    pet.monster.hit_points = pet.monster.stats.hit_points = 0;   // !alive()
    pet.monster.mode = "DT";
    pet.monster.mode_until = 1000;
    pet.monster.seed = d2d::rules::Rng{ 0xC0FFEE };

    world.fight.missiles.reserve(3);   // so the later references below survive every emplace_back
    auto& missile = world.fight.missiles.emplace_back();
    missile.owner = pet.monster.id;
    assert(!missile.owner_unit_seed);
    auto& other = world.fight.missiles.emplace_back();   // a second missile from the same pet: one unit, one seed, in game.exe
    other.owner = pet.monster.id;
    assert(!other.owner_unit_seed);
    auto& shot = world.fight.missiles.emplace_back();    // a Shadow's bow Attack (Fight::fire, launch): Missile::striker, not owner
    shot.striker = pet.monster.id;
    assert(!shot.owner_unit_seed);

    const Crowd crowd;
    world.fight.pets_turn(1000, 0.04f, crowd);

    assert(hero.pets.empty());                                            // the pet is gone, as game.exe's DT corpse isn't
    assert(missile.owner_unit_seed != nullptr);
    assert(missile.owner_unit_seed->low == 0xC0FFEEu && missile.owner_unit_seed->high == 666u);
    assert(other.owner_unit_seed == missile.owner_unit_seed);             // shared, not a second copy at the same state
    assert(shot.owner_unit_seed == missile.owner_unit_seed);              // the striker-keyed shot shares it too
    missile.owner_unit_seed->next();
    assert(other.owner_unit_seed->low == missile.owner_unit_seed->low);   // rolling one advances the other too
    std::puts("OK: a dropped pet's seed is kept for its in-flight missile's to-hit roll");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_missile_seed_kept: %s\n", error.what());
    return 1;
}
