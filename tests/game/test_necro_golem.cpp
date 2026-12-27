// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The golems' do (do 56, FUN_005c5100) against game.exe's rows (tools/emu/necro_golem.py): the pet is asked for with
// Skills' petmax calc, and a row without a `summon` class makes none. Fight::summon over made-up rows: casting more
// golems than petmax leaves petmax. Not covered: the spawn itself (FUN_0056d940: a full spot fails it there, and
// d2d's always places), the golem's stats (FUN_005c50c0: summon_stats.py), pettype and summode past their ranges.

#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

namespace {

constexpr int kClayGolem = 75, kGolemRow = 2;

struct Row { int petmax, asked, made; };
constexpr Row kRows[] = {
#include <necro_golem_cases.inc>
};

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    for (auto& diff : test.monster(kGolemRow, "claygolem").diff) diff.min_hp = diff.max_hp = 21;
    test.data.pet_types.push_back({ .type = "none" });
    test.data.pet_types.push_back({ .type = "golem", .group = 1, .base_max = 1 });
    auto& golem = test.skill(kClayGolem, "Clay Golem");
    golem.srvdofunc = d2d::rules::ServerDoFunction::kGolem;
    golem.summon = "claygolem";
    golem.pettype = "golem";
    return test;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    scene.stand(200, 200);
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    fight.skill_level = [](int) { return 1; };
    int checked = 0;
    for (const auto& row : kRows) {
        auto& skill = scene.test.data.skills.rows[std::size_t(kClayGolem)];
        skill.petmax = d2d::rules::compile_calc(std::to_string(row.petmax), scene.test.data.skills.names);
        assert(fight.summon_skill(skill));
        actor.pets.clear();
        for (int cast = 0; cast < row.asked + 2; ++cast)
            fight.summon(skill, 1, d2d::test::at_subtile(205), d2d::test::at_subtile(200), scene.now += 40);
        const auto alive = std::ranges::count_if(actor.pets, [](const Fight::Pet& pet) { return pet.monster.mode != "DT"; });
        assert(alive == (row.made ? row.asked : 0));
        assert(std::ranges::all_of(actor.pets, [&](const Fight::Pet& pet) { return pet.skill == kClayGolem; }));
        // A row with no summon class: nothing (game.exe returns before the spawn).
        auto unsummoning = skill;
        unsummoning.summon.clear();
        assert(!fight.summon_skill(unsummoning));
        ++checked;
    }
    std::printf("OK: %d golem casts as game.exe's (FUN_005c5100)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_necro_golem: %s\n", error.what());
    return 1;
}
