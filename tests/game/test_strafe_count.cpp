// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// How many arrows a Strafe has (FUN_005dacd0): the monsters within aurarange, at least min(calc3, calc1), at most
// calc1, as Fight::fire keeps them in strafe_left (one already shot). The counts are game.exe's
// (tools/emu/strafe_start.py); the data is made up.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>

using namespace d2d::game;

namespace {

struct Case { int monsters, calc1, calc3, clicked, arrows; };
constexpr Case kCases[] = {
#include "strafe_start_cases.inc"
};

constexpr int kSkill = 26, kOrigin = 50, kCells = 24, kSubtiles = kCells * 5, kRange = 30;

d2d::rules::Calc constant(int value) {
    d2d::rules::Calc calc;
    calc.code = { { d2d::rules::Calc::Const, value } };
    return calc;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    test.monster(1, "m1").is_att = true;
    test.data.missiles["arrow"].range = 20;
    Character character;
    character.character_class = d2d::d2s::kAmazon;
    character.name = "Amazon";
    World world(&test.data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    fight.skill_level = [](int) { return 1; };
    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(kCells, kCells, 0, 1);
    level.walk.assign(std::size_t(kSubtiles) * std::size_t(kSubtiles), 0);
    world.level = &level;
    fight.enter(&level);
    actor.player.x = (float(kOrigin) + 0.5f) / 5.f;
    actor.player.y = (float(kOrigin) + 0.5f) / 5.f;

    for (const auto& row : kCases) {
        auto& skill = test.skill(kSkill, "Strafe");
        skill.srvstfunc = d2d::rules::ServerStartFunction::kStrafe;
        skill.srvdofunc = d2d::rules::ServerDoFunction::kStrafe;
        skill.srvmissilea = "arrow";
        skill.aurarange = constant(kRange);
        skill.calc[0] = constant(row.calc1);
        skill.calc[2] = constant(row.calc3);
        fight.monsters.clear();
        for (int i = 0; i < row.monsters; ++i) {
            Monster monster;
            monster.type = 1;
            monster.id = i + 1;
            monster.mode = "NU";
            monster.stats.hit_points = 100;
            monster.set_life_fine(100 << 8);
            monster.unit.x = (float(kOrigin + 2 + i % 10) + 0.5f) / 5.f;
            monster.unit.y = (float(kOrigin + 2 + i / 10) + 0.5f) / 5.f;
            fight.add_monster(std::move(monster));
        }
        const int clicked = row.clicked != 0 && row.monsters > 0 ? 0 : -1;
        fight.fire(skill, 1000, { .x = actor.player.x, .y = actor.player.y, .target = clicked });
        // The first arrow leaves at once; with no monster there is none to shoot and the run ends.
        assert(actor.strafe_left == (row.monsters > 0 ? row.arrows - 1 : 0));
    }
    std::printf("strafe count: %zu cases\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
