// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Blade Shield's state goes on for auralencalc frames at the cast's level, and
// a recast replaces it (FUN_005d7a00), against game.exe's answers
// (tools/emu/blade_shield_start.py). Made-up rows (test_data.hpp): no game
// data.

#include <character.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct ShieldCase { int level, length, frames; };
#include "../blade_shield_start_cases.inc"

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.data.state_names = { "bladeshield" };
    auto& skill = test.skill(1, "Shield");
    skill.srvstfunc = d2d::rules::ServerStartFunction::kBladeShield;
    skill.srvdofunc = d2d::rules::ServerDoFunction::kBladeShield;
    skill.aurastate = "bladeshield";
    World world(&test.data, -1, -1);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    world.enter(character);
    for (const auto& [level, length, frames] : kShieldCases) {
        // game.exe puts nothing on for a length not over 0, where start_state puts an endless state:
        // row 277's length (500 + 125 a level) never is.
        if (frames == 0) continue;
        skill.auralen.code = { { d2d::rules::Calc::Const, length } };
        assert(world.fight.start_state(skill, level, 1000));
        assert(world.actor->self_states.size() == 1);
        const auto& state = world.actor->self_states.front();
        assert(state.skill == skill.id && state.level == level && state.until == 1000 + std::uint32_t(frames) * 40);
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_blade_shield_start: %s\n", error.what());
    return 1;
}
