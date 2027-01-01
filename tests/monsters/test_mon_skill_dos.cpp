// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Andariel's spray aim (srvdofunc 88, FUN_005cb580) and a monster's random
// curse (FUN_005ce2b0): rules::andariel_spray_aim over rules::direction64, and
// rules::kMonsterCurses / monster_curse_stats on the caster's seed, against
// game.exe's answers (tools/emu/mon_skill_dos.py). Needs no game data.
// --cases FILE: the answers to the oracle's case file.
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include "case_input.hpp"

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

// d2d's line for a case line, as the oracle's `game` prints one.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    using d2d::test::read_in;
    char kind = 0;
    fields >> kind;
    if (kind == 's') {
        int x = 0, y = 0, target_x = 0, target_y = 0, frame = 0;
        if (!read_in(fields, x, 1, 40000) || !read_in(fields, y, 1, 40000) || !read_in(fields, target_x, 1, 40000)
            || !read_in(fields, target_y, 1, 40000) || !read_in(fields, frame, 0, 64))
            throw std::invalid_argument("a malformed case line: " + line);
        const auto [aim_x, aim_y] = d2d::rules::andariel_spray_aim(d2d::rules::direction64(x, y, target_x, target_y), frame);
        return std::to_string(aim_x) + " " + std::to_string(aim_y);
    }
    std::uint32_t low = 0, high = 0;
    int param7 = 0;
    if (kind != 'c' || !(fields >> low >> high) || !read_in(fields, param7, -100, 101))
        throw std::invalid_argument("a malformed case line: " + line);
    d2d::rules::Rng seed{ low };
    seed.high = high;
    const int pick = seed(int(d2d::rules::kMonsterCurses.size()));
    std::string out = std::to_string(seed.low) + " " + std::to_string(seed.high) + " "
                      + std::to_string(d2d::rules::kMonsterCurses[std::size_t(pick)]);
    for (const auto& [stat, value] : d2d::rules::monster_curse_stats(pick, param7))
        out += " " + std::to_string(stat) + " " + std::to_string(value);
    return out;
}

// Answers mon_skill_dos.py's case file.
void run_cases(const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    while (std::getline(input, line))
        if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
}

// game.exe's answers.
struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "mon_skill_dos_cases.inc"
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
            std::fprintf(stderr, "game.exe '%s', d2d '%s' for %s\n", oracle_case.expect, got.c_str(), oracle_case.line);
    assert(wrong == 0);
    std::puts("OK: Andariel's spray aim (FUN_005cb580) and the random curse (FUN_005ce2b0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_mon_skill_dos: %s\n", error.what());
    return 1;
}
