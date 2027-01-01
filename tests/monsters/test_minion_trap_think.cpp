// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Special AI 14's think (FUN_005e2610) and Trap-Melee's (FUN_005fba60):
// tests/minion_trap_think_cases.inc holds game.exe's act and seed
// (tools/emu/minion_trap_think.py); d2d's thinks must give the same. In melee
// FUN_005e2610 steps the seed again before its A2.

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <monsters.hpp>
#include <rules.hpp>
#include <sstream>
#include <string>
#include <thinks.hpp>

using d2d::rules::MonAct;

namespace {

const char* const kCases[] = {
#include "minion_trap_think_cases.inc"
};

// One case line: d2d's answer must be game.exe's (FUN_005e2610 / FUN_005fba60).
void replay(const std::string& line) {
    std::istringstream fields(line);
    int think_row = 0, difficulty = 0, melee = 0, aip1 = 0, aip2 = 0, argument = 0;
    std::uint32_t low = 0, high = 0, want_low = 0, want_high = 0;
    std::string bar, act, other_bar;
    fields >> think_row >> difficulty >> melee >> aip1 >> aip2 >> low >> high >> bar >> act >> argument >> other_bar >> want_low >> want_high;
    assert(fields && bar == "|" && other_bar == "|");
    d2d::rules::Rng seed{ 1 };
    seed.low = low;
    seed.high = high;
    d2d::rules::Think got;
    if (think_row == 14) got = d2d::rules::minion_melee_think(melee != 0, seed);
    else {
        d2d::rules::ThinkIn input;
        input.in_melee = melee != 0;
        input.aip[0] = aip1;
        input.aip[1] = aip2;
        got = d2d::rules::mon_think("Trap-Melee", input, seed, [](int, bool) { return false; });
    }
    if (act == "walk") assert(got.act == MonAct::walk);
    else if (act == "stand") assert(got.act == MonAct::idle && got.n == argument);
    else assert(act == "mode" && got.act == (argument == 4 ? MonAct::a1 : MonAct::a2));
    assert(seed.low == want_low && seed.high == want_high);
}

}  // namespace

// Every committed case (FUN_005e2610 / FUN_005fba60).
int main() try {
    for (const char* line : kCases) replay(line);
    std::printf("ok: %zu thinks\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_minion_trap_think: %s\n", error.what());
    return 1;
}
