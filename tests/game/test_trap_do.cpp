// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A trap's cast makes one trap at its point, levelled by the skill's level, and
// none without a MonStats class (FUN_005d6170 -> FUN_005d5e10), against
// game.exe's answers (tools/emu/trap_do.py). Made-up rows (test_data.hpp): no
// game data.

#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct TrapCase { int level, known, made, bonus; };
#include "../trap_do_cases.inc"

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.monster(0, "trap");
    auto& skill = test.skill(1, "Sentry");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kTrap;
    World world(&test.data, -1, -1);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    character.stats.values[d2d::d2s::kLevel] = 30;
    world.enter(character);
    for (const auto& [level, known, made, bonus] : kTrapCases) {
        skill.summon = known != 0 ? "trap" : "nothing";
        world.actor->pets.clear();
        world.fight.summon(skill, level, 12.5f, 14.5f, 1000);
        assert(world.actor->pets.size() == std::size_t(made));
        if (made == 0) continue;
        const auto& pet = world.actor->pets.front();
        assert(pet.skill == skill.id && pet.level == bonus);
        assert(float(pet.monster.unit.x) == 12.5f && float(pet.monster.unit.y) == 14.5f);
        assert(pet.monster.stats.level == d2d::rules::summon_level(30, 0, bonus));
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_trap_do: %s\n", error.what());
    return 1;
}
