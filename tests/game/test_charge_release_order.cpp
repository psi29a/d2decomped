// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A finishing hit releases the charges by their states' ids, not in the order
// they were gained (FUN_005d5220, the list at the data tables' +0x16c). Made-up
// rows (test_data.hpp): no game data.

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
#include <tuple>
#include <vector>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

int main() try {
    d2d::test::TestData test;
    test.data.state_names = { "earlier", "later" };              // by id
    test.data.missiles["spark"];
    for (const auto& [id, name, state] : { std::tuple{ 1, "Later", "later" }, std::tuple{ 2, "Earlier", "earlier" } }) {
        auto& skill = test.skill(id, name);
        skill.aurastate = state;
        skill.prgfunc = { ServerDoFunction::kReleaseNova, ServerDoFunction::kNone, ServerDoFunction::kNone };
        skill.srvmissilea = "spark";
    }
    World world(&test.data, -1, -1);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    world.enter(character);
    world.fight.skill_level = [](int) { return 1; };
    world.fight.charge(*test.data.skills.get(1), 0);                // the later state's first
    world.fight.charge(*test.data.skills.get(2), 0);
    std::vector<Fight::Charge> held = world.actor->charges;
    d2d::rules::Rng seed{ 5 };
    world.fight.release(held, 10.f, 10.f, 1000, false, seed);
    const auto& missiles = world.fight.missiles;                 // a nova of 64 each
    assert(held.empty() && missiles.size() == 128);
    assert(missiles.front().skill == 2 && missiles.back().skill == 1);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_release_order: %s\n", error.what());
    return 1;
}
