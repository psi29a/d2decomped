// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Fire Claws' strike (srvstfunc 58, FUN_005c7e00): calc1 is the damage % on its record, over the whole weapon
// (SrcDam), and it lands as a skill's strike with the row's ResultFlags (FUN_0056e680 ORs them on a hit). The
// cases are game.exe's answers (tools/emu/monsk_druid_strikes.py); the real Fight::swing on made-up rows.

#include <character.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

namespace {

struct ClawCase { int calc1, damage_pct; };

#include "../fire_claws_cases.inc"

constexpr int kSkill = 1, kSrcDam = 128;

}  // namespace

int main() try {
    for (const auto& row : kClawCases) {
        d2d::test::TestData test;
        auto& skill = test.skill(kSkill, "Fire Claws");
        skill.srvstfunc = d2d::rules::ServerStartFunction::kFireClaws;
        skill.srvdofunc = d2d::rules::ServerDoFunction::kResolveHit;
        skill.calc[0] = d2d::rules::compile_calc(std::to_string(row.calc1), test.data.skills.names);
        skill.srcdam = kSrcDam;
        skill.result_flags = 8;
        World world(&test.data, -1, -1);
        Character character;
        character.character_class = d2d::d2s::kDruid;
        character.name = "Druid";
        world.enter(character);
        world.fight.skill_level = [](int) { return 1; };
        world.actor->swing_skill = kSkill;
        const auto swing = world.fight.swing();
        assert(swing.ed_pct == row.damage_pct);
        assert(swing.srcdam == kSrcDam && swing.knockback);
    }
    std::puts("OK: Fire Claws' strike adds calc1 % to the whole weapon's damage");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_fire_claws_swing: %s\n", error.what());
    return 1;
}
