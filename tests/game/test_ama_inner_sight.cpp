// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Inner Sight and Slow Missiles (do 6: FUN_005db1c0, each unit FUN_005db150) against game.exe's rows
// (tools/emu/ama_inner_sight.py): the state on the monsters within aurarange of the caster for auralen frames, on
// every difficulty (no AiCurseDivisor), no random number taken; and which monsters the walk takes (FUN_0056b7e0 with
// FUN_0056b3e0): never the caster's side, a boss only under Inner Sight, a noAura one under neither. Fight::spot over
// made-up rows, cast by the player and by the merc. Not covered: hostile players (d2d puts no state on them), the
// walk's rooms.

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

struct Cast { int id; const char* name; const char* state; std::uint32_t filter; };
constexpr Cast kSkills[] = { { 8, "Inner Sight", "innersight", 0x8583 }, { 17, "Slow Missiles", "slowmissiles", 0xc583 } };

struct Taken { std::uint32_t filter; int align, boss, no_aura, taken; };
constexpr Taken kWalk[] = {
#include <ama_inner_sight_walk_cases.inc>
};

// The monster row of a walk case: the zombie (kZombie), then its boss and noAura kinds.
int kind_row(const Taken& row) { return d2d::test::kZombie + row.boss + 2 * row.no_aura; }

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.data.curse_divisor = { 1, 2, 4 };
    for (const auto& cast : kSkills) {
        auto& skill = test.skill(cast.id, cast.name);
        skill.auratarget = cast.state;
        skill.srvdofunc = d2d::rules::ServerDoFunction::kStateAroundCaster;
        skill.aura_filter = cast.filter;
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
    for (int kind = 1; kind < 4; ++kind) {
        auto& type = scene.test.monster(d2d::test::kZombie + kind, "zombie" + std::to_string(kind));
        type.boss_column = (kind & 1) != 0;
        type.no_aura = (kind & 2) != 0;
    }
    auto& fight = scene.world.fight;
    for (const auto& row : kWalk)
        for (const auto& cast : kSkills) {
            if (cast.filter != row.filter) continue;
            auto& skill = scene.test.data.skills.rows[std::size_t(cast.id)];
            skill.auralen = d2d::rules::compile_calc("200", scene.test.data.skills.names);
            skill.aurarange = d2d::rules::compile_calc("5", scene.test.data.skills.names);
            for (const bool merc : { false, true }) {
                fight.monsters.clear();
                // Beside the caster; the merc stands away from the player, out of its own reach.
                const int at_x = merc ? 300 : 200;
                auto& monster = scene.add(at_x + 1, 200);
                monster.type = kind_row(row);
                monster.align = row.align;
                scene.now += 100000;
                const d2d::game::Fight::Caster by_merc{ .x = d2d::test::at_subtile(at_x), .y = d2d::test::at_subtile(200), .merc = true };
                fight.skill_level = [](int) { return 1; };
                fight.spot(skill, scene.now, merc ? by_merc : fight.player_caster(cast.id));
                assert(fight.monsters[0].states.empty() == (row.taken == 0));
                ++checked;
            }
        }
    std::printf("OK: %d Inner Sight / Slow Missiles casts as game.exe's (FUN_005db1c0)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_ama_inner_sight: %s\n", error.what());
    return 1;
}
