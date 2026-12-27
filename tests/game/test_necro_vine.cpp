// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The vine's level (do 115, FUN_005c6a80) against game.exe's rows (tools/emu/necro_vine.py): calc2, no lower than 1,
// and no MonLvl defence or attack rating added for it. Fight::summon over made-up rows. Not covered: the spawn
// (FUN_0056d940), the vine_beast state (the client's), the passives (FUN_005c4470).

#include <d2s_items.hpp>
#include <monsters.hpp>
#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

namespace {

constexpr int kVines = 241, kVineRow = 2;

struct Row { int calc2, level; };
constexpr Row kRows[] = {
#include <necro_vine_cases.inc>
};

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    auto& creature = test.monster(kVineRow, "vinecreature");
    creature.no_ratio = true;                  // its stats as written, as every player summon's row
    for (auto& diff : creature.diff) {
        diff.min_hp = diff.max_hp = 30;
        diff.armor_class = 25;
    }
    for (int level = 1; level <= 130; ++level) test.mon_level(level, 100, 1000, 1000, 100);
    auto& vines = test.skill(kVines, "Vines");
    vines.srvdofunc = d2d::rules::ServerDoFunction::kVine;
    vines.summon = "vinecreature";
    return test;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    scene.stand(200, 200);
    auto& fight = scene.world.fight;
    auto& actor = *scene.world.actor;
    actor.character.stats.values[d2d::d2s::kLevel] = 40;
    fight.skill_level = [](int) { return 1; };
    int checked = 0;
    for (const auto& row : kRows) {
        auto& skill = scene.test.data.skills.rows[std::size_t(kVines)];
        skill.calc[1] = d2d::rules::compile_calc(std::to_string(row.calc2), scene.test.data.skills.names);
        actor.pets.clear();
        fight.summon(skill, 1, d2d::test::at_subtile(205), d2d::test::at_subtile(200), scene.now += 40);
        assert(actor.pets.size() == 1);
        const auto& vine = actor.pets[0].monster;
        assert(vine.stats.level == row.level);
        assert(vine.stats.armor_class == 25);
        ++checked;
    }
    std::printf("OK: %d vine levels as game.exe's (FUN_005c6a80)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_necro_vine: %s\n", error.what());
    return 1;
}
