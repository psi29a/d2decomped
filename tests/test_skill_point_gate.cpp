// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// May a skill take a point (rules::can_learn): the character level against
// reqlevel plus the points already in it, and the reqskills learned, against
// stock 1.14d's FUN_006447d0, run by tools/emu/skill_point_gate.py: 2000
// cases. No game data needed. With a cases file argument (skill_point_gate.py's
// `gen` output) it prints its `game` lines instead, to diff.
#include <case_input.hpp>
#include <points.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>

namespace {

constexpr int kSkills = 4;   // the oracle's Skills rows; skill 0 is the one asked about

struct Case { int clvl, reqlevel; std::array<int, 3> req; std::array<int, kSkills> levels; int answer; };
constexpr Case kCases[] = {
#include "skill_point_gate_cases.inc"
};

// d2d's answer for one case: class 0's skills 0..3, skill 0 needing reqlevel and
// the reqskills; a level of -1 (no entry in game.exe's list) is no points.
bool learnable(const Case& one) {
    d2d::rules::Tables tables;
    auto& skills = tables.class_skills[0];
    skills.resize(kSkills);
    skills[0].req_level = one.reqlevel;
    skills[0].max_level = 0x10000;   // FUN_006447d0 has no max: the server tests it after (FUN_004aa8b0)
    for (std::size_t k = 0; k < one.req.size(); ++k) skills[0].req[k] = std::clamp(one.req[k], -1, kSkills - 1);
    std::array<std::uint8_t, 30> levels{};
    for (std::size_t k = 0; k < one.levels.size(); ++k) levels[k] = std::uint8_t(std::clamp(one.levels[k], 0, 255));
    return d2d::rules::can_learn(tables, 0, 0, levels, one.clvl, {});   // no stat requirement: any attributes pass
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("cannot read the case file ") + argv[1]);
        int seq = 0, count = 0;
        Case one{};
        auto& req = one.req;
        auto& levels = one.levels;
        while (d2d::test::read_case(input, seq, one.clvl, one.reqlevel, req[0], req[1], req[2], levels[0], levels[1], levels[2], levels[3])) {
            for (const int skill : req)
                if (skill < -1 || skill >= kSkills) throw std::invalid_argument("a reqskill outside -1.." + std::to_string(kSkills - 1));
            for (const int level : levels)
                if (level < -1 || level > 255) throw std::invalid_argument("a level outside -1..255: " + std::to_string(level));
            std::printf("%d %d %d %d %d %d %d %d %d %d %d\n", seq, one.clvl, one.reqlevel, req[0], req[1], req[2], levels[0], levels[1], levels[2], levels[3],
                        learnable(one) ? 1 : 0);
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
        return 0;
    }
    int learned = 0;
    for (const auto& one : kCases) {
        const bool answer = learnable(one);
        if (answer != (one.answer != 0)) std::fprintf(stderr, "FAIL: clvl %d reqlevel %d points %d: d2d %d, game.exe %d\n", one.clvl, one.reqlevel, one.levels[0], int(answer), one.answer);
        assert(answer == (one.answer != 0));
        learned += int(answer);
    }
    assert(learned > 0 && learned < int(std::size(kCases)));   // both answers drawn
    // One point a level past reqlevel: Fire Ball (reqlevel 12) at level 12 takes its first, not a second.
    {
        Case fire_ball{ .clvl = 12, .reqlevel = 12, .req = { -1, -1, -1 }, .levels = { 0, 0, 0, 0 }, .answer = 0 };
        assert(learnable(fire_ball));
        fire_ball.levels[0] = 1;
        assert(!learnable(fire_ball));
        fire_ball.clvl = 13;
        assert(learnable(fire_ball));
    }
    std::printf("skill point gate: %zu cases match\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_point_gate: %s\n", error.what());
    return 1;
}
