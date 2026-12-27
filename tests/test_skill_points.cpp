// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A skill point spent (FUN_00570080) and Akara's skill reset (FUN_00570360):
// one point a level where the row has no skpoints calc (no shipped row has
// one), and every base level comes back as a point. rules::learn_skill and
// rules::respec against game.exe's answers. Needs no game data.
// --cases FILE: the answers to tools/emu/skill_points.py's case file.
#include <d2s_items.hpp>
#include <points.hpp>
#include <rules.hpp>

#include "case_input.hpp"

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

// d2d's answer to `seq learn points level` or `seq reset points l0..l29`.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, points = 0;
    std::string kind;
    using d2d::test::read_in;
    if (!(fields >> seq >> kind) || !read_in(fields, points, -1, 100)) throw std::invalid_argument("a malformed case line: " + line);
    d2d::d2s::Stats stats;
    stats.values[d2d::d2s::kSkillPts] = points;
    stats.values[d2d::d2s::kLevel] = 99;
    if (kind == "learn") {
        int level = 0;
        if (!read_in(fields, level, 0, 19)) throw std::invalid_argument("a malformed case line: " + line);
        d2d::rules::Tables tables;                  // a skill with no level or stat in its way
        tables.class_skills[0].emplace_back().req_level = 1;
        std::array<std::uint8_t, 30> levels{};
        levels[0] = static_cast<std::uint8_t>(level);
        const bool learned = d2d::rules::learn_skill(tables, 0, 0, levels, stats, {});
        return std::to_string(seq) + " " + std::to_string(int(learned)) + " " + std::to_string(stats.values[d2d::d2s::kSkillPts]) + " "
            + std::to_string(int(levels[0]));
    }
    for (auto& skill_level : stats.skills) {
        int level = 0;
        if (!read_in(fields, level, 0, 20)) throw std::invalid_argument("a malformed case line: " + line);
        skill_level = static_cast<std::uint8_t>(level);
    }
    d2d::rules::respec(stats, {}, {});
    std::string out = std::to_string(seq) + " " + std::to_string(stats.values[d2d::d2s::kSkillPts]);
    for (const auto skill_level : stats.skills) out += " " + std::to_string(int(skill_level));
    return out;
}

// Answers skill_points.py's case file.
void run_cases(const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    while (std::getline(input, line))
        if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
}

// game.exe's answers to 300 cases.
struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "skill_points_cases.inc"
};

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        run_cases(argv[2]);
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "skill points: game.exe '%s', d2d '%s'\n", oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: a skill point spent and reset (FUN_00570080, FUN_00570360)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_points: %s\n", error.what());
    return 1;
}
