// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Release 37's ring missiles live at most 77 frames (their path callback,
// FUN_005d40f0), against game.exe's answers (tools/emu/ring_range.py). Made-up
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
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

namespace {

struct RangeCase { int total, left; };
#include "../ring_range_cases.inc"

}  // namespace

int main() try {
    d2d::test::TestData test;
    auto& spark = test.data.missiles["spark"];
    auto& skill = test.skill(1, "Ring");
    skill.prgfunc = { ServerDoFunction::kReleaseMissileAtUnits, ServerDoFunction::kNone, ServerDoFunction::kNone };
    skill.srvmissilea = "spark";
    skill.aurarange.code = { { d2d::rules::Calc::Const, 4 } };
    World world(&test.data, -1, -1);
    Character character;
    character.character_class = d2d::d2s::kAssassin;
    character.name = "Assassin";
    world.enter(character);
    for (const auto& [total, left] : kRangeCases) {
        spark.range = total;
        world.fight.pending.clear();
        d2d::rules::Rng seed{ 5 };
        std::vector<Fight::Charge> held{ { 1, 1, 1, ~0u } };
        world.fight.release(held, 10.f, 10.f, 1000, false, seed);
        assert(!world.fight.pending.empty());
        for (const auto& missile : world.fight.pending) assert(missile.dies == 1000 + std::uint32_t(left) * 40);
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_release_ring_range: %s\n", error.what());
    return 1;
}
