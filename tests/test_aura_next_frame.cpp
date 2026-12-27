// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// An aura's next pulse (FUN_0056cda0, FUN_0056cd50): perdelay under 6 is 5,
// and the pulse lands on the first game frame after now that is 1 more than
// a multiple of it, so auras of one perdelay pulse together whenever each
// began. rules::aura_next_frame. Needs no game data.
// --cases FILE: `seq next` for each tools/emu/aura_arm.py case line.
#include <skills.hpp>

#include "case_input.hpp"

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

// game.exe's answers (tools/emu/aura_arm.py inc 400 1): frame, perdelay, next pulse.
struct OracleCase { int frame, perdelay, next; };
constexpr OracleCase kOracleCases[] = {
#include "aura_arm_cases.inc"
};

// Answers aura_arm.py's case file, `seq fn frame perdelay` a line.
void run_cases(const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    int seq = 0, frame = 0, perdelay = 0;
    std::string function;
    while (d2d::test::read_case(input, seq, function, frame, perdelay)) {
        if (frame < 0 || frame > (1 << 30) || perdelay > (1 << 30)) throw std::invalid_argument("a case out of range");
        std::printf("%d %d\n", seq, d2d::rules::aura_next_frame(frame, perdelay));
    }
}

}  // namespace

// The fixture and the pulse rule; with --cases, the oracle's case file.
int main(int argc, char** argv) try {
    using d2d::rules::aura_next_frame;
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        run_cases(argv[2]);
        return 0;
    }
    for (const auto& oracle_case : kOracleCases)
        assert(aura_next_frame(oracle_case.frame, oracle_case.perdelay) == oracle_case.next);
    // perdelay 50, the paladin auras': frames 1, 51, 101, ...
    assert(aura_next_frame(1, 50) == 51);
    assert(aura_next_frame(2, 50) == 51);
    assert(aura_next_frame(50, 50) == 51);
    assert(aura_next_frame(51, 50) == 101);    // a pulse at 51 arms the next at 101, never 51 again
    assert(aura_next_frame(77, 50) == 101);
    // A blank perdelay (the druid spirits' auras, the masteries) is 0: 5 frames.
    assert(aura_next_frame(1, 0) == 6 && aura_next_frame(6, 0) == 11 && aura_next_frame(9, 0) == 11);
    assert(aura_next_frame(9, 5) == 11 && aura_next_frame(9, 3) == 11);
    assert(aura_next_frame(9, 6) == 13);       // 6 is kept
    // Two auras that began apart pulse on the same frames.
    int first = 3, second = 40;
    for (int step = 0; step < 4; ++step) { first = aura_next_frame(first, 50); second = aura_next_frame(second, 50); }
    assert(first == second && first == 201);
    std::puts("OK: an aura's next pulse (FUN_0056cda0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
