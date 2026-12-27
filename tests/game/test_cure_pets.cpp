// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A well's and a healer's cure on the player's pets: life filled and poison,
// freeze and curse cleared (FUN_005856a0 for a well, FUN_00578ca0 for a
// healer). A well counts only the life; a healer counts each.
// Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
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
    std::puts("OK: a well and a healer clear a pet's poison, freeze and curse");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cure_pets: %s\n", error.what());
    return 1;
}
