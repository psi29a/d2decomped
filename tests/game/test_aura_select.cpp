// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A right skill set to an aura (cmd::SelectSkill) arms its first pulse as game.exe's FUN_005701b0 ->
// FUN_0056ff10 does (tests/aura_select_cases.inc, tools/emu/aura_select.py): the next frame on its
// perdelay's grid, nothing for a level of 0 or a skill that's no aura.
#include <character.hpp>
#include <fight.hpp>
#include <protocol.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

struct SelectCase { int frame, aura, immediate, level, perdelay, cast, next; };
constexpr SelectCase kCases[] = {
#include "../aura_select_cases.inc"
};
constexpr int kAura = 102;
constexpr std::uint32_t kUntouched = 7;

}   // namespace

int main() try {
    d2d::test::TestData test;
    d2d::game::Character character;
    d2d::game::World world(&test.data, -1, -1);
    world.enter(character);
    int level = 0;
    world.fight.skill_level = [&level](int) { return level; };
    auto& actor = *world.actor;
    int armed = 0;
    for (const auto& row : kCases) {
        auto& skill = test.skill(kAura, "Holy Fire");
        skill.aura = row.aura != 0;
        skill.immediate = row.immediate != 0;
        skill.perdelay_calc.code = { { d2d::rules::Calc::Const, row.perdelay } };
        level = row.level;
        actor.aura_next = kUntouched;
        actor.aura = 0;
        world.apply(d2d::game::cmd::SelectSkill{ kAura, false }, std::uint32_t(row.frame) * 40);
        assert(actor.aura == (row.aura != 0 ? kAura : 0));
        assert(actor.aura_next == (row.next != 0 ? std::uint32_t(row.next) * 40 : kUntouched));
        if (row.next != 0) ++armed;
        actor.aura_next = kUntouched;
        world.apply(d2d::game::cmd::SelectSkill{ kAura, true }, std::uint32_t(row.frame) * 40);   // the left hand's arms nothing
        assert(actor.aura_next == kUntouched);
    }
    assert(armed > 0);
    std::printf("OK: %d auras armed as game.exe's\n", armed);
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
