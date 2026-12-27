// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Fade Automap option's values (rules::AutomapFade) against game.exe's FUN_0045a4c0 / FUN_004576f0 /
// FUN_004576c0: after each step, the value the map draws with and the saved one. The fixture is
// tools/emu/automap_fade.py's. Needs no game data.
#include <automap_fade.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>
#include <string>

namespace {

// d2d's two values after each op of a case line, written as game.exe's answers are.
std::string answer(const std::string& line) {
    std::istringstream fields(line);
    std::string seq, ops;
    if (!(fields >> seq >> ops)) throw std::invalid_argument("a malformed case line: " + line);
    d2d::rules::AutomapFade fade;
    int option = 0;
    bool mini = false;
    std::string out = seq;
    std::istringstream list(ops);
    for (std::string op; std::getline(list, op, ';');) {
        const auto value = [&] {
            const int number = op.size() == 2 ? op[1] - '0' : -1;
            if (number < 0 || number > 3) throw std::invalid_argument("a malformed op: " + line);
            return number;
        };
        if (op[0] == 'L') option = fade.frame(value(), mini, false);
        else if (op[0] == 'S') mini = value() != 0;
        else if (op[0] == 'C') option = fade.frame(value() == option ? (value() + 1) % 4 : value(), mini, false);
        else if (op[0] == 'H') option = fade.frame((option + 1) % 4, mini, false);
        else option = fade.frame(option, mini, true);
        out += ' ' + std::to_string(option) + ',' + std::to_string(fade.saved);
    }
    return out;
}

struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "automap_fade_cases.inc"
};

}  // namespace

// game.exe's frozen runs.
int main() try {
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "automap fade: '%s':\n game.exe '%s'\n d2d      '%s'\n", oracle_case.line, oracle_case.expect, got.c_str());
    assert(wrong == 0);
    std::puts("OK: the Fade Automap option's values (FUN_004576f0, FUN_004576c0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_automap_fade: %s\n", error.what());
    return 1;
}
