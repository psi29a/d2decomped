// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The colour a pet is drawn in (FUN_00466360, FUN_004791b0, FUN_00477530): a Necromancer's skeleton by its owner,
// any other its type's TransLvl; tables 0 and 1 are drawn for the two skeleton classes only.
// Made-up data (test_data.hpp): the rule, not the game's numbers.

#include <level.hpp>
#include <player_relations.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

void raise_two(World::Player& owner, const Level& field) {
    for (const int row : { 0, 1 }) {
        auto& pet = owner.pets.emplace_back();
        pet.where = &field;
        pet.monster.type = row;
        pet.monster.id = owner.id * 10 + row;
        pet.monster.hit_points = pet.monster.stats.hit_points = 50;
        if (row == 0) pet.monster.npc.utrans = { 255, 255, 255 };
        else pet.monster.npc.trans_lvl = 1;                  // Fenris's
    }
}

}  // namespace

int main() try {
    d2d::test::TestData fixture;
    fixture.monster(0, "necroskeleton");
    fixture.monster(1, "fenris");
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    World world(&fixture.data, -1, -1);
    world.level = &field;
    world.fight.mon_level = &field;
    auto& self = *world.actor;
    auto& other = world.add_player();
    world.actor = &self;
    raise_two(self, field);
    raise_two(other, field);

    const auto friends = world.view();
    assert(friends.pets.size() == 2 && friends.party_pets.size() == 2);
    assert(friends.pets[0].npc.colour == 1 && friends.pets[1].npc.colour == 3);
    assert(friends.party_pets[0].npc.colour == 1 && friends.party_pets[1].npc.colour == 3);
    self.relations.add(self.id, other.id, false);
    self.relations.set(self.id, other.id, d2d::rules::kRelationHostile, true);
    const auto foes = world.view();
    assert(foes.pets[0].npc.colour == 1 && foes.party_pets[0].npc.colour == 0 && foes.party_pets[1].npc.colour == 3);

    for (const int skeleton : { 0x16b, 0x16c }) assert(Npc::palshift_table(0, skeleton) == 0 && Npc::palshift_table(1, skeleton) == 1);
    assert(Npc::palshift_table(0, 0) == -1 && Npc::palshift_table(1, -1) == -1);
    assert(Npc::palshift_table(3, 421) == 3 && Npc::palshift_table(7, 0x16b) == 7 && Npc::palshift_table(8, 0x16b) == -1);
    std::puts("OK: a pet's colour by its owner and its type");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_colour: %s\n", error.what());
    return 1;
}
