// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A vulture's height, a Vile Child's facing and a catapult's ball against game.exe's (monster_looks_cases.inc:
// tools/emu/monster_looks.py).

#include <births.hpp>
#include <flight.hpp>
#include <motion.hpp>
#include <rules.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <map>
#include <string_view>
#include <vector>

int main() try {
    struct Legs { std::array<int, 3> frames, heights; };
    const std::vector<Legs> flights{
#define FLIGHTS
#include "monster_looks_cases.inc"
#undef FLIGHTS
    };
    int differ = 0;
    for (const auto& given : flights) {
        d2d::rules::Flight flight;
        std::uint32_t now_ms = 1000;
        for (std::size_t leg = 0; leg < given.frames.size(); ++leg) {
            flight.turn(leg % 2 == 0, now_ms);
            now_ms += std::uint32_t(given.frames[leg]) * 40;
            const int height = -d2d::rules::motion_draw(flight.motion, int((now_ms - flight.since) / 40)).z;
            if (height == given.heights[leg]) continue;
            ++differ;
            std::printf("flight %d %d %d, leg %zu: %d up, game.exe %d\n", given.frames[0], given.frames[1], given.frames[2], leg, height, given.heights[leg]);
        }
    }

    struct Child { int mother, off_x, off_y, facing; };
    const std::vector<Child> children{
#define CHILDREN
#include "monster_looks_cases.inc"
#undef CHILDREN
    };
    std::map<std::array<int, 3>, int> turned;
    for (const auto& child : children) turned[{ child.mother, child.off_x, child.off_y }] = child.facing;
    for (int facing = 0; facing < 64; ++facing)
        for (int off_x = -4; off_x <= 4; ++off_x)
            for (int off_y = -4; off_y <= 4; ++off_y) {
                const auto found = turned.find({ facing, off_x, off_y });
                if (d2d::rules::nest_child_facing(facing, off_x, off_y) == (found == turned.end() ? 0 : found->second)) continue;
                ++differ;
                std::printf("child at %d, %d of a mother facing %d differs\n", off_x, off_y, facing);
            }

    struct Ball { std::uint32_t seed; int row; };
    const std::vector<Ball> balls{
#define BALLS
#include "monster_looks_cases.inc"
#undef BALLS
    };
    const std::map<int, std::string_view> names{ { 406, "catapultchargedball on" }, { 410, "catapult spike ball on" }, { 415, "catapult cold ball on" },
                                                 { 418, "catapult plague ball on" }, { 421, "catapult meteor ball on" } };
    for (const auto& given : balls) {
        d2d::rules::Rng seed{ given.seed };
        if (names.at(given.row) == d2d::rules::catapult_ball(seed)) continue;
        ++differ;
        std::printf("seed %u: not missile %d\n", given.seed, given.row);
    }
    std::printf("%zu flights, %zu children turned, %zu balls, %d differ\n", flights.size(), children.size(), balls.size(), differ);
    return differ == 0 && !flights.empty() && children.size() == 63 && !balls.empty() ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_looks: %s\n", error.what());
    return 1;
}
