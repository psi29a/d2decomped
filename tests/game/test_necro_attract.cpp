// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Attract (do 59: FUN_005c3b90, its walk's callback FUN_005c3b30) against game.exe's rows
// (tools/emu/necro_attract.py): the monster cast at is taken only when FUN_005c31f0 lets (evil, AI swappable, alive,
// out of town, hostile), made neutral with the state till auralen / AiCurseDivisor, and the monsters round it go for
// it (kind 2) till then. No random number is taken. Fight::spot over made-up rows. Not covered: a walked champion,
// unique or boss with MonStats switchai, which game.exe's callback refuses and d2d's takes (strike.cpp:
// necro-amazon-verified.md); the walk's rooms and aurafilter; the state's end.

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

constexpr int kAttract = 86;

struct Row { int align, dead, swaps, town, taken; };
constexpr Row kRows[] = {
#include <necro_attract_cases.inc>
};

// The made-up rows the casts read.
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.data.curse_divisor = { 1, 2, 4 };
    auto& skill = test.skill(kAttract, "Attract");
    skill.auratarget = "attract";
    skill.srvdofunc = d2d::rules::ServerDoFunction::kAttract;
    test.state("attract", true);
    return test;
}

// `monster` as `row`'s kind: a champion's AI doesn't swap.
void shape(Monster& monster, const Row& row) {
    monster.align = row.align;
    if (row.dead) { monster.hit_points = 0; monster.mode = "DD"; }
    if (!row.swaps) monster.boss = d2d::rules::Boss::champion;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    scene.stand(200, 200);
    int checked = 0;
    for (const auto& [level, difficulty, divisor] : { std::tuple{ 1, 0, 1 }, std::tuple{ 20, 1, 2 }, std::tuple{ 30, 2, 4 } }) {
        // Attract's aurarangecalc (ln12: 9) and auralencalc (ln34: 300 + 90 a level), written out.
        const int radius = 9, frames = 300 + (level - 1) * 90, length = frames / divisor;
        auto& skill = scene.test.data.skills.rows[std::size_t(kAttract)];
        skill.aurarange = d2d::rules::compile_calc(std::to_string(radius), scene.test.data.skills.names);
        skill.auralen = d2d::rules::compile_calc(std::to_string(frames), scene.test.data.skills.names);
        for (const auto& row : kRows) {
            auto& fight = scene.world.fight;
            fight.game_difficulty = difficulty;
            // The one cast at.
            fight.monsters.clear();
            shape(scene.add(300, 200), row);
            const auto seed = scene.world.actor->seed.low;
            scene.cast(kAttract, level, 0, 300, 200);
            const auto& lure = fight.monsters[0];
            assert((lure.curse.skill == kAttract) == (row.taken != 0));
            assert(lure.align == (row.taken ? 1 : row.align));
            if (row.taken) assert(lure.curse.until == scene.now + std::uint32_t(length) * 40);
            assert(scene.world.actor->seed.low == seed);
            ++checked;

            // One beside a lure taken: on the radius, and a subtile past it.
            if (row.align == 0 && !row.dead && !row.swaps) continue;   // the difference above
            for (const auto& [off, reached] : { std::pair{ radius, true }, std::pair{ radius + 1, false } }) {
                fight.monsters.clear();
                scene.add(300, 200);
                shape(scene.add(300 + off, 200), row);
                scene.cast(kAttract, level, 0, 300, 200);
                const auto& beside = fight.monsters[1];
                const bool drawn = row.taken != 0 && reached;
                assert(beside.set_kind == (drawn ? 2 : 0));
                if (drawn) assert(beside.set_id == fight.monsters[0].id && beside.set_until == fight.monsters[0].curse.until);
                ++checked;
            }
        }
    }
    std::printf("OK: %d Attract cases as game.exe's (FUN_005c3b90, FUN_005c3b30)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_necro_attract: %s\n", error.what());
    return 1;
}
