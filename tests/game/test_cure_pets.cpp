// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A well's and a healer's cure on the player's pets: life filled and poison,
// freeze and curse cleared (FUN_005856a0 for a well, FUN_00578ca0 for a
// healer). A well counts only the life; a healer counts each. Life is in
// 256ths: a missing fraction is healed and counted, the merc's too.
// Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <ai/units.hpp>
#include <character.hpp>
#include <fight.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

// The player's pet, poisoned, frozen and cursed, `life` under its full life.
Monster& afflict(World& world, int life) {
    auto& pet = world.actor->pets.front();
    auto& monster = pet.monster;
    monster.hit_points = monster.stats.hit_points - life;
    monster.poison_until = 90'000;
    monster.poison_rate = 1.;
    monster.frozen_until = 90'000;
    monster.curse = { 66, 1, 90'000 };
    pet.curse = { 66, 1, 90'000 };
    return monster;
}

// Whether nothing is left on it and its life is full.
bool clean(const World& world) {
    const auto& pet = world.actor->pets.front();
    const auto& monster = pet.monster;
    return monster.hit_points == monster.stats.hit_points && monster.poison_until == 0 && monster.poison_rate == 0
           && monster.frozen_until == 0 && monster.curse.until == 0 && pet.curse.until == 0;
}

}  // namespace

int main() try {
    d2d::test::TestData fixture;
    Character character;
    character.name = "Keeper";
    World world(&fixture.data, -1, -1);
    world.enter(character);
    Fight::Hero::Pet pet;
    pet.monster.stats.hit_points = 100;
    world.actor->pets.push_back(std::move(pet));

    afflict(world, 40);
    assert(world.fight.cure(1000, true));
    assert(clean(world));                              // the old port left the poison, the freeze and the curse
    afflict(world, 0);
    assert(!world.fight.cure(1000, true));                // a well counts only a pet's life
    assert(clean(world));
    afflict(world, 0);
    assert(world.fight.cure(1000, false));                // a healer counts them
    assert(clean(world));
    assert(!world.fight.cure(1000, false));

    auto& unit = world.actor->pets.front().monster;
    for (const bool well : { true, false }) {
        unit.life_frac = 100;                             // full whole points, under its life
        assert(world.fight.cure(1000, well));
        assert(unit.life_fine() == unit.max_life_fine());
        unit.max_life_frac = unit.life_frac = 40;         // full at a maximum with a fraction
        assert(!world.fight.cure(1000, well));
        assert(unit.life_fine() == unit.max_life_fine());   // not raised past it
        unit.max_life_frac = unit.life_frac = 0;
    }

    world.actor->merc_st.life = 80;
    auto& merc = world.actor->merc.emplace();
    merc.set_life_fine(world.fight.merc_max_life() << 8);
    assert(!world.fight.cure(1000, true));
    for (const bool well : { true, false }) {
        merc.life_frac = 100;
        assert(world.fight.cure(1000, well));
        assert(merc.life_fine() == world.fight.merc_max_life() << 8);
    }
    std::puts("OK: a well and a healer clear a pet's poison, freeze and curse");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cure_pets: %s\n", error.what());
    return 1;
}
