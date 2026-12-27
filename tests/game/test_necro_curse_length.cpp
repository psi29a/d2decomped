// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// How long a curse stays on each difficulty, against game.exe's FUN_005c37a0: auralen over DifficultyLevels
// AiCurseDivisor (tools/emu/necro_curse_length.py's rows) for Confuse (FUN_005c3f20), Attract (FUN_005c3bcc), Dim
// Vision and Terror (FUN_005c3400), through Fight::spot over made-up rows. The other curses keep auralen
// (skills.md "Curse lengths"). Not covered: a length under 25 frames, which d2d raises to 25 and game.exe doesn't
// (no 1.14d row gets that low: necro-amazon-verified.md).

#include <skill_scene.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

namespace {

struct Row { int difficulty, divisor, auralen, length; };
constexpr Row kRows[] = {
#include <necro_curse_length_cases.inc>
};

struct Curse { int id; const char* name; const char* state; ServerDoFunction function; bool divided; };
constexpr Curse kCurses[] = {
    { 81, "Confuse", "confuse", ServerDoFunction::kConfuse, true },
    { 86, "Attract", "attract", ServerDoFunction::kAttract, true },
    { 71, "Dim Vision", "dimvision", ServerDoFunction::kCurse, true },
    { 77, "Terror", "terror", ServerDoFunction::kCurse, true },
    { 66, "Amplify Damage", "amplifydamage", ServerDoFunction::kCurse, false },
};

// Each curse, its auralen written per row below, and its state (a curse).
d2d::test::TestData rows() {
    d2d::test::TestData test;
    test.data.curse_divisor = { 1, 2, 4 };
    for (const auto& curse : kCurses) {
        auto& skill = test.skill(curse.id, curse.name);
        skill.auratarget = curse.state;
        skill.srvdofunc = curse.function;
        skill.aurarange = d2d::rules::compile_calc("6", test.data.skills.names);
        test.state(curse.state, true);
    }
    return test;
}

}  // namespace

// Each frozen game.exe row against d2d's own function.
int main() try {
    d2d::test::SkillScene scene(rows());
    scene.stand(200, 200);
    int checked = 0;
    for (const auto& row : kRows) {
        assert(scene.test.data.curse_divisor[std::size_t(row.difficulty)] == row.divisor);
        for (const auto& curse : kCurses) {
            scene.test.data.skills.rows[std::size_t(curse.id)].auralen =
                d2d::rules::compile_calc(std::to_string(row.auralen), scene.test.data.skills.names);
            scene.world.fight.game_difficulty = row.difficulty;
            scene.world.fight.monsters.clear();
            scene.add(210, 200);
            scene.cast(curse.id, 1, 0, 210, 200);
            const auto& monster = scene.world.fight.monsters[0];
            assert(monster.curse.skill == curse.id);
            const int length = curse.divided ? row.length : row.auralen;
            assert(monster.curse.until == scene.now + std::uint32_t(length) * 40);
            ++checked;
        }
    }
    std::printf("OK: %d curse lengths as game.exe's (FUN_005c37a0)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_necro_curse_length: %s\n", error.what());
    return 1;
}
