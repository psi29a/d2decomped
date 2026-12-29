// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Berserk (srvstfunc 39, FUN_005d97f0): calc1 is the strike's damage %, calc4 over 0 the % of its physical turned
// to the skill's element, and its state lasts calc2 frames, 10 when that's 0 or less. The cases are game.exe's
// answers (tools/emu/monsk_bar_skills.py); the real Fight::swing and Fight::self_state on made-up rows.

#include <character.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

namespace {

struct BerserkCase { int calc1, calc2, calc4, damage_pct, converted_pct, frames; };

#include "../berserk_cases.inc"

constexpr int kSkill = 1, kMagic = 4;
constexpr std::uint32_t kNow = 40000;

}  // namespace

int main() try {
    for (const auto& row : kBerserkCases) {
        d2d::test::TestData test;
        auto& skill = test.skill(kSkill, "Berserk");
        skill.srvstfunc = d2d::rules::ServerStartFunction::kBerserk;
        skill.srvdofunc = d2d::rules::ServerDoFunction::kResolveHit;
        const auto calc = [&](int value) { return d2d::rules::compile_calc(std::to_string(value), test.data.skills.names); };
        skill.calc[0] = calc(row.calc1); skill.calc[1] = calc(row.calc2); skill.calc[3] = calc(row.calc4);
        skill.etype = kMagic;
        World world(&test.data, -1, -1);
        Character character;
        character.character_class = d2d::d2s::kBarbarian;
        character.name = "Barbarian";
        world.enter(character);
        world.fight.skill_level = [](int) { return 1; };
        world.actor->swing_skill = kSkill;
        const auto swing = world.fight.swing();
        assert(swing.ed_pct == row.damage_pct);
        assert(swing.conv_pct == std::max(row.converted_pct, 0));
        assert(row.converted_pct <= 0 || swing.conv_type == kMagic);
        world.fight.self_state(skill, kNow);
        assert(!world.actor->self_states.empty());
        assert(world.actor->self_states.back().until == kNow + std::uint32_t(row.frames) * 40);
    }
    std::puts("OK: Berserk's damage, conversion and state length are game.exe's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_berserk_swing: %s\n", error.what());
    return 1;
}
