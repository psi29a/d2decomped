// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Trap 8's family, veto and count (FUN_005822f0, FUN_005474c0, FUN_00582250):
// rules::trap_undead on the level's act and the object seed's step against
// game.exe's answers. Needs no game data.
// --cases FILE: the answers to tools/emu/chest_trap_dispatch.py's case file.
#include <rules.hpp>
#include <shrines.hpp>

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
#include <vector>

namespace {

// d2d's answer to a case line `seq level seed hi count ids...`, as World::spring_trap asks it.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    using d2d::test::read_in;
    int seq = 0, level = 0, count = 0;
    std::uint32_t seed = 0, high = 0;
    if (!(fields >> seq) || !read_in(fields, level, 1, 200) || !(fields >> seed >> high) || !read_in(fields, count, 0, 32))
        throw std::invalid_argument("a malformed case line: " + line);
    std::vector<int> region(static_cast<std::size_t>(count));
    for (int& id : region)
        if (!read_in(fields, id, 0, 0x7fff)) throw std::invalid_argument("a malformed case line: " + line);
    d2d::rules::Rng objects{ seed };
    objects.high = high;
    const int family = d2d::rules::trap_undead(region, d2d::rules::level_act(level));
    const int made = family < 0 ? 0 : int(objects.next() & 1) + 1;
    if (family < 0) objects.next();   // game.exe draws the count before it looks
    return std::to_string(seq) + " fam=" + std::to_string(family) + " n=" + std::to_string(made) + " seed=" + std::to_string(objects.low)
           + "," + std::to_string(objects.high);
}

// Answers chest_trap_dispatch.py's case file.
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
#include "chest_trap_cases.inc"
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
            std::fprintf(stderr, "trap 8: game.exe '%s', d2d '%s'\n", oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: trap 8's undead (FUN_005822f0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_chest_trap_undead: %s\n", error.what());
    return 1;
}
