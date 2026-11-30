// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// An enemy aura's element roll for one pulse (FUN_0056e0c0, once before
// do 66's and do 81's walk), frozen from tools/emu/aura_roll.py: the roll
// and the owner's seed after. With a file of the oracle's `game` lines,
// checks those instead.

#include <case_input.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>

namespace {

struct Case { int elo, ehi; std::uint32_t low, high; int roll; std::uint32_t low_after, high_after; };

constexpr Case kCases[] = {
#include "aura_roll_cases.inc"
};

bool matches(const Case& test) {
    d2d::rules::Rng seed{ test.low };
    seed.high = test.high;
    const int roll = d2d::rules::aura_element_roll(test.elo, test.ehi, seed);
    return roll == test.roll && seed.low == test.low_after && seed.high == test.high_after;
}

}  // namespace

int main(int argc, char** argv) try {
    std::size_t count = 0;
    if (argc > 1) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error("cannot read the case file");
        Case test{};
        while (d2d::test::read_case(file, test.elo, test.ehi, test.low, test.high, test.roll, test.low_after, test.high_after)) {
            if (!matches(test)) throw std::runtime_error("a case differs from game.exe");
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
    } else {
        for (const auto& test : kCases) assert(matches(test));
        count = std::size(kCases);
    }
    std::printf("OK: %zu aura element rolls match game.exe\n", count);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_aura_roll: %s\n", error.what());
    return 1;
}
