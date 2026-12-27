// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Releases 37 and 143 step the caster's seed once before anything (FUN_005d4e70,
// FUN_005d4f40), even with no missile for the count, as Fists of Fire's first
// charge. tools/emu/release_ring.py runs game.exe's. Made-up rows
// (test_data.hpp): no game data.

#include <character.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

int main() try {
    d2d::test::TestData test;
    test.data.state_names = { "charged" };
    auto& skill = test.skill(1, "Ring");
    skill.aurastate = "charged";
    World world(&test.data, -1, -1);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    world.enter(character);
    world.fight.skill_level = [](int) { return 1; };
    for (const auto func : { ServerDoFunction::kReleaseMissileAtUnits, ServerDoFunction::kReleaseMissileAtUnitsSecondScan }) {
        skill.prgfunc = { func, ServerDoFunction::kNone, ServerDoFunction::kNone };   // no srvmissilea
        world.fight.charge(skill, 0);
        std::vector<Fight::Charge> held = world.actor->charges;
        world.actor->charges.clear();
        d2d::rules::Rng seed{ 5 }, stepped{ 5 };
        static_cast<void>(stepped.next());
        world.fight.release(held, 10.f, 10.f, 1000, false, seed);
        assert(world.fight.missiles.empty() && world.fight.pending.empty());
        assert(seed.low == stepped.low && seed.high == stepped.high);
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_release_ring_seed: %s\n", error.what());
    return 1;
}
