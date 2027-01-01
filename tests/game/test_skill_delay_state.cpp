// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The casting delay a do leaves (FUN_0056ef90, state skilldelay): now plus the row's `delay` when that isn't 0,
// over whatever delay stood. Fight::start_delay against game.exe's answers (tools/emu/skill_delay_state.py).

#include <fight.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

using namespace d2d::game;

namespace {

struct Case { int frame, delay, left, after; };
constexpr Case kCases[] = {
#include "skill_delay_cases.inc"
};

constexpr int kSkill = 5;

}  // namespace

int main() try {
    d2d::test::TestData test;
    auto& skill = test.skill(kSkill, "Blizzard");
    World world(&test.data, -1, -1);
    auto& actor = *world.actor;
    actor.swing_skill = kSkill;
    for (const auto& row : kCases) {
        skill.delay.code = { { d2d::rules::Calc::Const, row.delay } };
        const std::uint32_t now = std::uint32_t(row.frame) * 40;
        actor.skill_delay = row.left < 0 ? 0 : now + std::uint32_t(row.left) * 40;
        world.fight.start_delay(now);
        assert(actor.skill_delay == (row.after < 0 ? 0 : now + std::uint32_t(row.after) * 40));
    }
    std::printf("OK: %zu rows of FUN_0056ef90\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_skill_delay_state: %s\n", error.what());
    return 1;
}
