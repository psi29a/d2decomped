// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What a client puts on a monster as it's born against game.exe's (monster_births_cases.inc: tools/emu/monster_births.py inc).

#include <births.hpp>
#include <motion.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <vector>

int main() try {
    struct Place { int x, y, z; };
    struct Overlay { int kind, first, then; };
    struct Case { int row; Overlay overlay; std::array<int, 3> place; int rise, rise_to, missile; Place drawn[3]; };
    const std::vector<Case> cases{
#include "monster_births_cases.inc"
    };
    int differ = 0, looks = 0;
    for (const auto& given : cases) {
        const bool look = given.overlay.kind != 0 || given.place != std::array{ 0, 0, 0 };
        const auto* birth = d2d::rules::monster_birth(given.row);
        looks += look;
        bool same = look == (birth != nullptr);
        if (birth) {
            const int kind = birth->overlay < 0 ? 0 : birth->loops ? 3 : birth->then >= 0 ? 4 : 2;
            const d2d::rules::MotionRecord motion{ .position = birth->place, .velocity = { 0, 0, birth->rise }, .limit = { 0, 0, birth->rise_to }, .until_over = birth->until_over };
            constexpr std::array<int, 3> kSteps{ 1, 30, 120 };
            for (std::size_t at = 0; at < kSteps.size(); ++at) {
                const auto drawn = d2d::rules::motion_draw(motion, kSteps[at]);
                same = same && given.drawn[at].x == drawn.x && given.drawn[at].y == drawn.y && given.drawn[at].z == drawn.z;
            }
            same = same && kind == given.overlay.kind && std::max(birth->overlay, 0) == given.overlay.first && std::max(birth->then, 0) == given.overlay.then
                && std::array<int, 3>{ birth->place[0], birth->place[1], birth->place[2] } == given.place && birth->rise == given.rise && birth->rise_to == given.rise_to;
        }
        if (same) continue;
        ++differ;
        std::printf("row %d differs\n", given.row);
    }
    std::printf("%zu rows, %d looks, %d differ\n", cases.size(), looks, differ);
    return differ == 0 && looks == int(std::size(d2d::rules::kMonsterBirths)) ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_births: %s\n", error.what());
    return 1;
}
