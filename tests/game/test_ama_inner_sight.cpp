// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Inner Sight and Slow Missiles (do 6: FUN_005db1c0, each unit FUN_005db150) against game.exe's rows
// (tools/emu/ama_inner_sight.py): the state on the monsters within aurarange of the caster for auralen frames, on
// every difficulty (no AiCurseDivisor), no random number taken. Fight::spot over made-up rows. Only evil, plain
// monsters: d2d's walk has no aurafilter, so it takes the caster's side, a boss under Slow Missiles and a noAura
// monster, which game.exe's doesn't (strike.cpp: necro-amazon-verified.md).

#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

namespace {

struct Row { int auralen, aurarange, length, radius; };
constexpr Row kRows[] = {
#include <ama_inner_sight_cases.inc>
};

struct Cast { int id; const char* name; const char* state; };
constexpr Cast kSkills[] = { { 8, "Inner Sight", "innersight" }, { 17, "Slow Missiles", "slowmissiles" } };

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.data.curse_divisor = { 1, 2, 4 };
    for (const auto& cast : kSkills) {
        auto& skill = test.skill(cast.id, cast.name);
        skill.auratarget = cast.state;
        skill.srvdofunc = d2d::rules::ServerDoFunction::kStateAroundCaster;
        test.state(cast.state);
    }
    return test;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    scene.stand(200, 200);
    int checked = 0;
    for (const auto& row : kRows)
        for (const auto& cast : kSkills) {
            auto& skill = scene.test.data.skills.rows[std::size_t(cast.id)];
            skill.auralen = d2d::rules::compile_calc(std::to_string(row.auralen), scene.test.data.skills.names);
            skill.aurarange = d2d::rules::compile_calc(std::to_string(row.aurarange), scene.test.data.skills.names);
            for (const int difficulty : { 0, 2 }) {
                auto& fight = scene.world.fight;
                fight.game_difficulty = difficulty;
                fight.monsters.clear();
                scene.add(200 + row.radius, 200);
                scene.add(200, 200 + row.radius + 1);
                auto& dead = scene.add(205, 200);
                dead.hit_points = 0;
                dead.mode = "DD";
                const auto seed = scene.world.actor->seed.low;
                scene.cast(cast.id, 1, -1, 300, 300);      // the target point plays no part
                const auto holds = [&](const Monster& monster) {
                    // Whether this skill's state is on it.
                    return std::ranges::any_of(monster.states, [&](const Monster::SkillState& held) {
                        return held.skill == cast.id && held.until == scene.now + std::uint32_t(row.length) * 40;
                    });
                };
                assert(holds(fight.monsters[0]));
                assert(!holds(fight.monsters[1]) && fight.monsters[1].states.empty());
                assert(fight.monsters[2].states.empty());
                assert(scene.world.actor->seed.low == seed);
                ++checked;
            }
        }
    std::printf("OK: %d Inner Sight / Slow Missiles casts as game.exe's (FUN_005db1c0)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_ama_inner_sight: %s\n", error.what());
    return 1;
}
