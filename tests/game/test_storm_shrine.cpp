// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Storm shrine's life loss (FUN_00582da0) on a player's life stat and on a monster.
// `--storm-shrine` is the d2d side of tools/emu/storm_shrine.py: each case (`type life pct`: 0 a player's life stat,
// 1 a monster made with that life; the shrine's Arg0) and `| life'`, its life after storm_life.
// Without arguments it replays tests/storm_shrine_cases.inc (game.exe's own code, tools/emu/storm_shrine.py inc
// 2000 1) and checks that --storm-shrine refuses what the oracle refuses.

#include "../case_input.hpp"
#include "../storm_shrine_cases.inc"

#include <ai/units.hpp>
#include <world/internal.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

// A case's life after the storm: a player's life stat as it is, a monster's through its hit_points and life_frac.
std::int64_t storm_case(int type, int life, int pct) {
    if (type == 0) {
        std::int64_t stat = life;
        storm_life(stat, pct);
        return stat;
    }
    Monster monster;
    monster.set_life_fine(life);
    storm_life(monster, pct);
    return monster.life_fine();
}

// tools/emu/storm_shrine.py's cases, its bounds (type 0 / 1, life 0..2^31 - 1, pct 0..100) refused alike.
// `rows`: what the cases gave, else printed.
int storm_cases(std::istream& input, std::vector<std::int64_t>* rows = nullptr) {
    int type = 0, life = 0, pct = 0, count = 0;
    while (d2d::test::read_case(input, type, life, pct)) {
        const std::string line = std::to_string(type) + ' ' + std::to_string(life) + ' ' + std::to_string(pct);
        if ((type != 0 && type != 1) || life < 0 || pct < 0 || pct > 100) throw std::invalid_argument("a case out of range: " + line);
        const std::int64_t after = storm_case(type, life, pct);
        if (rows) rows->push_back(after);
        else std::printf("%s | %lld\n", line.c_str(), static_cast<long long>(after));
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// Made-up rows --storm-shrine refuses, as storm_shrine.py does: a field missing or one too many, a word, a type past
// 1, a life under 0 or past 32 bits, a pct past 0..100, no case at all.
int refused() {
    for (const char* text : { "0 100\n", "0 100 50 1\n", "0 x 50\n", "2 100 50\n", "0 -1 50\n", "1 2147483648 50\n",
                              "0 100 101\n", "1 100 -1\n", "\n" }) {
        std::istringstream input(text);
        std::vector<std::int64_t> rows;
        bool refused = false;
        try { storm_cases(input, &rows); } catch (const std::exception&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--storm-shrine took a bad case: ") + text);
    }
    std::printf("OK: --storm-shrine refuses a missing or extra field, a word, a type, life or pct out of bounds and no case\n");
    return 0;
}

// tests/storm_shrine_cases.inc through --storm-shrine's reader: each case's life after as game.exe's.
int frozen() {
    std::string text;
    for (const auto& row : kStormShrineCases)
        text += std::to_string(row.type) + ' ' + std::to_string(row.life) + ' ' + std::to_string(row.pct) + '\n';
    std::istringstream input(text);
    std::vector<std::int64_t> rows;
    storm_cases(input, &rows);
    int differ = 0;
    for (std::size_t k = 0; k < rows.size(); ++k)
        if (rows[k] != kStormShrineCases[k].after) {
            if (++differ <= 5)
                std::fprintf(stderr, "differ: %d %d %d: game %d, d2d %lld\n", kStormShrineCases[k].type, kStormShrineCases[k].life,
                             kStormShrineCases[k].pct, kStormShrineCases[k].after, static_cast<long long>(rows[k]));
        }
    if (rows.size() != std::size(kStormShrineCases) || differ != 0)
        throw std::runtime_error(std::to_string(differ) + " of " + std::to_string(std::size(kStormShrineCases)) + " frozen cases differ");
    std::printf("OK: %zu frozen Storm shrine cases as game.exe's\n", rows.size());
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc < 2 ? "--frozen" : argv[1];
    if (argc > 2 || (mode != "--frozen" && mode != "--storm-shrine")) {
        std::fprintf(stderr, "usage: test_storm_shrine [--storm-shrine < cases]\n");
        return 2;
    }
    if (mode == "--storm-shrine") return storm_cases(std::cin);
    frozen();
    return refused();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_storm_shrine: %s\n", error.what());
    return 1;
}
