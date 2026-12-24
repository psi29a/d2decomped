// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The player's death played out (FUN_0057fca0), and an act change in a classic game (FUN_0053acc0), empty the PetType
// lists (FUN_00575bc0): every pet of a row from 1 dies, one of row 0 ("none") doesn't, and the merc dies to be paid
// for. Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kWolfSkill = 5, kLooseSkill = 6;

Fight::Pet pet_of(int skill, int unit_id) {
    Fight::Pet pet;
    pet.skill = skill;
    pet.monster.type = 1;
    pet.monster.id = unit_id;
    pet.monster.hit_points = pet.monster.stats.hit_points = 40;
    return pet;
}

void give_company(World& world, const Level& level) {
    auto& hero = *world.actor;
    for (auto& pet : { pet_of(kWolfSkill, 100), pet_of(kLooseSkill, 101) }) hero.pets.push_back(pet);
    for (auto& pet : hero.pets) pet.where = &level;
    hero.merc.emplace();
    hero.merc->type = 1;
    hero.merc->id = 102;
    hero.merc->hit_points = hero.merc->stats.hit_points = 60;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.monster(1, "wolf");
    test.skill(kWolfSkill, "Summon Wolf").pettype = "wolf";
    test.skill(kLooseSkill, "Summon Loose").pettype = "none";
    test.data.skills.rows[kWolfSkill].aurastate = "wolf";
    test.state("wolf").row = 3;
    test.data.disguise_rows = { 3 };
    test.data.pet_types.resize(2);
    test.data.pet_types[0].type = "none";
    test.data.pet_types[1].type = "wolf";
    Level camp, sands;
    camp.id = d2d::rules::level_ids::kRogueEncampment;
    sands.id = d2d::rules::level_ids::kLutGholein;
    camp.ds1 = sands.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    camp.walk.assign(1600, 0);
    sands.walk.assign(1600, 0);

    {   // The death played out.
        World world(&test.data, -1, -1);
        world.level = &camp;
        world.fight.enter(&camp);
        give_company(world, camp);
        world.fight.pets_die(4000);
        const auto& hero = *world.actor;
        assert(hero.pets[0].monster.mode == "DT" && !hero.pets[0].monster.alive());
        assert(hero.pets[1].monster.mode == "NU" && hero.pets[1].monster.alive());
        assert(hero.merc && hero.merc->mode == "DT" && !hero.merc->alive());
        assert(!hero.character.header.merc_dead);          // its death's still playing
        world.fight.revive(8000);
        assert(!hero.merc && hero.character.header.merc_dead);
    }
    for (const bool expansion : { true, false }) {
        World world(&test.data, -1, -1);
        world.level = &camp;
        world.fight.enter(&camp);
        world.fight.game_expansion = expansion;
        world.fight.skill_level = world.fight.skill_base = [](int) { return 1; };
        give_company(world, camp);
        world.actor->self_states.push_back({ kWolfSkill, 1, ~0u });
        world.act_change();
        assert(world.actor->self_states.empty());                  // the shape goes in either (FUN_00646020)
        const auto& hero = *world.actor;
        assert(hero.pets[0].monster.alive() == expansion);
        assert(hero.merc.has_value() == expansion && hero.character.header.merc_dead != expansion);
    }
    {   // A hit on a Shadow takes its remhit state (States.txt; Cloak of Shadows alone) off, not another (FUN_005d6410).
        test.data.skills.rows[kLooseSkill].aurastate = "cloak";
        test.state("cloak").remhit = true;
        World world(&test.data, -1, -1);
        auto shadow = pet_of(kWolfSkill, 103);
        shadow.buffs = { { kWolfSkill, 1, ~0u }, { kLooseSkill, 1, ~0u } };
        world.fight.pet_hurt(shadow, 0, 4000, 0, false, 0, false);
        assert(shadow.buffs.size() == 2);
        world.fight.pet_hurt(shadow, 5, 4000, 0, false, 0, false);
        assert(shadow.buffs.size() == 1 && shadow.buffs.front().skill == kWolfSkill);
    }
    std::puts("OK: a death and a classic act change take the pets and the merc");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pets_die: %s\n", error.what());
    return 1;
}
