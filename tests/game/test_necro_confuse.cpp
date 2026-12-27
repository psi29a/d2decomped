// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Whom Confuse takes (do 61: FUN_005c3f20, each unit FUN_005c3de0, the gate FUN_005c3d50) and what it does to one,
// against game.exe's rows (tools/emu/necro_confuse.py): evil, hostile, alive and AI swappable; a taken one is put on
// the caster's side of nobody (alignment 1) with the state and its think's kind 3 till auralen / AiCurseDivisor. No
// random number is taken. Fight::spot over made-up rows, the lengths and radius shaped as Confuse's (ln34, ln12). Not
// covered: the aurafilter walk's rooms, the passive stats, the state's end.

#include <ai/units.hpp>
#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <tuple>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kConfuse = 81;

struct Row { int align, dead, swaps, taken; };
constexpr Row kRows[] = {
#include <necro_confuse_cases.inc>
};

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.data.curse_divisor = { 1, 2, 4 };
    auto& skill = test.skill(kConfuse, "Confuse");
    skill.auratarget = "confuse";
    skill.srvdofunc = d2d::rules::ServerDoFunction::kConfuse;
    test.state("confuse", true);
    return test;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    scene.stand(200, 200);
    int checked = 0;
    for (const auto& [level, difficulty, divisor] : { std::tuple{ 1, 0, 1 }, std::tuple{ 20, 1, 2 }, std::tuple{ 30, 2, 4 } }) {
        // Confuse's aurarangecalc (ln12: 6 + 1 a level) and auralencalc (ln34: 250 + 50 a level), written out.
        const int radius = 6 + level - 1, frames = 250 + (level - 1) * 50, length = frames / divisor;
        auto& skill = scene.test.data.skills.rows[std::size_t(kConfuse)];
        skill.aurarange = d2d::rules::compile_calc(std::to_string(radius), scene.test.data.skills.names);
        skill.auralen = d2d::rules::compile_calc(std::to_string(frames), scene.test.data.skills.names);
        for (const auto& row : kRows) {
            // On the radius and a subtile past it, the target point at (300, 200).
            for (const auto& [off, reached] : { std::pair{ radius, true }, std::pair{ radius + 1, false } }) {
                auto& fight = scene.world.fight;
                fight.game_difficulty = difficulty;
                fight.monsters.clear();
                auto& monster = scene.add(300 + off, 200);
                monster.align = row.align;
                if (row.dead) { monster.hit_points = 0; monster.mode = "DD"; }
                if (!row.swaps) monster.boss = d2d::rules::Boss::champion;
                const auto seed = scene.world.actor->seed.low;
                const auto unit_seed = monster.seed.low;
                scene.cast(kConfuse, level, -1, 300, 200);
                const bool taken = row.taken != 0 && reached;
                assert((monster.curse.skill == kConfuse) == taken);
                assert(monster.align == (taken ? 1 : row.align));
                assert(monster.set_kind == (taken ? 3 : 0));
                if (taken) {
                    assert(monster.curse.until == scene.now + std::uint32_t(length) * 40);
                    assert(monster.set_until == monster.curse.until);
                }
                assert(scene.world.actor->seed.low == seed && monster.seed.low == unit_seed);
                ++checked;
            }
        }
    }
    std::printf("OK: %d Confuse cases as game.exe's (FUN_005c3f20 -> FUN_005c3de0)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_necro_confuse: %s\n", error.what());
    return 1;
}
