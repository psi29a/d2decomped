// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A dead merc's resurrection (FUN_00579c00): the hire NPCs, the price and the gold and stash left, by d2d's
// rules::kMercNpcs and rules::resurrect_merc, against game.exe's answers. Needs no game data.
// Not compared: a live merc (game.exe raises and charges for it; d2d refuses, and no client offers it).
// --cases FILE: the answers to the case lines of tools/emu/npc_resurrect.py.
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <hire.hpp>
#include <rules.hpp>

#include "case_input.hpp"

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

// d2d's answer to a case line `seq talk class merc level gold stash`.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, talk = 0, cls = 0, merc = 0, level = 0, gold = 0, stash = 0;
    if (!(fields >> seq >> talk >> cls) || !d2d::test::read_in(fields, merc, 0, 2) || !d2d::test::read_in(fields, level, 1, 99) || !(fields >> gold >> stash))
        throw std::invalid_argument("a malformed case line: " + line);
    d2d::d2s::Header header;
    header.merc_seed = merc != 0 ? 1U : 0U;
    header.merc_dead = merc == 2;
    d2d::d2s::Stats stats;
    stats.values[d2d::d2s::kGold] = gold;
    stats.values[d2d::d2s::kGoldBank] = stash;
    const bool hirer = std::ranges::find(d2d::rules::kMercNpcs, cls) != d2d::rules::kMercNpcs.end();
    const auto result = hirer ? d2d::rules::resurrect_merc(level, header, stats) : d2d::rules::Trade::refused;
    return std::to_string(seq) + " code=" + std::to_string(int(result)) + " gold=" + std::to_string(stats.values[d2d::d2s::kGold])
           + " stash=" + std::to_string(stats.values[d2d::d2s::kGoldBank]) + " merc=" + (merc == 0 ? "none" : header.merc_dead ? "dead" : "alive");
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "npc_resurrect_cases.inc"
};

}  // namespace

// game.exe's frozen answers; with --cases, the oracle's case lines.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        std::ifstream input(argv[2]);
        if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
        std::string line;
        while (std::getline(input, line))
            if (!line.empty()) std::printf("%s\n", answer(line).c_str());
        return 0;
    }
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "resurrect: game.exe '%s', d2d '%s'\n", oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: a dead merc's resurrection (FUN_00579c00)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_npc_resurrect: %s\n", error.what());
    return 1;
}
