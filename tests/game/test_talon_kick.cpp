// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A Dragon Talon kick's ED % and weapon share (FUN_005d5880), against
// game.exe's answers (tools/emu/talon_kick.py). Made-up rows (test_data.hpp)
// with row 255's Param1, Param2 and SrcDam: no game data.

#include <character.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct KickCase { int level, ed, srcdam; };
#include "../talon_kick_cases.inc"

}  // namespace

int main() try {
    d2d::test::TestData test;
    auto& skill = test.skill(1, "Kick");
    skill.srvstfunc = d2d::rules::ServerStartFunction::kDragonTalon;
    skill.par[0] = kPar1;
    skill.par[1] = kPar2;
    skill.srcdam = kRowSrcDam;
    World world(&test.data, -1, -1);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    world.enter(character);
    for (const auto& [level, ed, srcdam] : kKickCases) {
        const auto swing = world.fight.skill_swing(skill, level, world.fight.calc_env(), true);
        assert(swing.kick && swing.ed_pct == ed && swing.srcdam == srcdam);
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_talon_kick: %s\n", error.what());
    return 1;
}
