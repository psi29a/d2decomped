// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Leap Attack's landing by its target (FUN_00645ca0): two subtiles past it
// over the AI distance, the free spot nearest the target when that one is
// blocked, then a clear line. rules::leap_attack_landing against game.exe's
// answers, the points it asks about included. Needs no game data.
// --cases FILE: the answers to tools/emu/leap_attack_spot.py's case file.
#include <leap.hpp>

#include "case_input.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

namespace {

using Spot = std::optional<std::pair<int, int>>;

// One point as the oracle writes it: `x,y`, `-` for none.
std::string word(const Spot& spot) {
    return spot ? std::to_string(spot->first) + "," + std::to_string(spot->second) : std::string("-");
}

// d2d's answer to a case line `seq cx cy tx ty blocked found sx sy clear`.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    constexpr int kEdge = 40'000;
    int seq = 0, caster_x = 0, caster_y = 0, target_x = 0, target_y = 0, is_blocked = 0, found = 0, spot_x = 0, spot_y = 0, clear = 0;
    using d2d::test::read_in;
    if (!(fields >> seq) || !read_in(fields, caster_x, 0, kEdge) || !read_in(fields, caster_y, 0, kEdge)
        || !read_in(fields, target_x, 0, kEdge) || !read_in(fields, target_y, 0, kEdge) || !read_in(fields, is_blocked, 0, 1)
        || !read_in(fields, found, 0, 1) || !read_in(fields, spot_x, 0, kEdge) || !read_in(fields, spot_y, 0, kEdge)
        || !read_in(fields, clear, 0, 1))
        throw std::invalid_argument("a malformed case line: " + line);
    Spot asked, sought, ended;
    const Spot landed = d2d::rules::leap_attack_landing(caster_x, caster_y, target_x, target_y,
        [&](int at_x, int at_y) { asked = { at_x, at_y }; return is_blocked != 0; },
        [&](int at_x, int at_y) -> Spot {
            sought = { at_x, at_y };
            if (!found) return std::nullopt;
            return std::pair{ spot_x, spot_y };
        },
        [&](int at_x, int at_y) { ended = { at_x, at_y }; return clear != 0; });
    return std::to_string(seq) + " b=" + word(asked) + " f=" + word(sought) + " l=" + word(ended) + " r=" + word(landed);
}

// Answers leap_attack_spot.py's case file.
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
#include "leap_attack_cases.inc"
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
            std::fprintf(stderr, "leap attack: game.exe '%s', d2d '%s'\n", oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: Leap Attack's landing (FUN_00645ca0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_leap_attack_landing: %s\n", error.what());
    return 1;
}
