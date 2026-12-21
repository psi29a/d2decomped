// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A skill start's line test (Skills.txt lineofsight) against stock 1.14d's FUN_0056f640
// run by tools/emu/skill_sight.py (skill_sight_cases.inc): rules::start_sight_open over
// the case's collision words, from the target point to the caster. No game data needed.
#include <start_sight.hpp>

#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Wall { int x, y, bits; };
struct Case { int lineofsight, kind, target_x, target_y, caster_x, caster_y, started, count; Wall walls[12]; };

constexpr Case kCases[] = {
#include "skill_sight_cases.inc"
};

}   // namespace

int main() try {
    int bad = 0;
    for (const auto& one : kCases) {
        const auto blocked = [&](int at_x, int at_y, int mask) {
            for (int index = 0; index < one.count; ++index)
                if (one.walls[index].x == at_x && one.walls[index].y == at_y) return (one.walls[index].bits & mask) != 0;
            return false;
        };
        const bool started = d2d::rules::start_sight_open(one.lineofsight, one.target_x, one.target_y, one.caster_x, one.caster_y, blocked);
        if (started != (one.started != 0) && ++bad <= 10)
            std::printf("FAIL lineofsight %d (%d,%d) -> (%d,%d): %d, game.exe %d\n", one.lineofsight, one.target_x, one.target_y, one.caster_x,
                        one.caster_y, int(started), one.started);
    }
    std::printf("%zu cases, %d wrong\n", std::size(kCases), bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
