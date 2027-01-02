// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Tainted Sun's darkness timer: the ticks FUN_0059edc0 queues it at
// (FUN_004bc500(quest seed, 15, 17)) and the quest seed after, frozen
// from tools/emu/eclipse_period.py. With a file of `low high ticks
// low_after high_after` lines (eclipse_period.py game), checks those.

#include <act2/tainted_sun.hpp>
#include <case_input.hpp>
#include <rules.hpp>
#include <vendor.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>

namespace {

struct Case { std::uint32_t low, high; int ticks; std::uint32_t low_after, high_after; };

constexpr Case kCases[] = {
#include "eclipse_period_cases.inc"
};

bool matches(const Case& test) {
    d2d::rules::Rng quest_seed{ test.low };
    quest_seed.high = test.high;
    using Quest = d2d::rules::TaintedSunQuest;
    const int ticks = d2d::rules::store_range(quest_seed, Quest::kDarkLow, Quest::kDarkHigh);
    return ticks == test.ticks && quest_seed.low == test.low_after && quest_seed.high == test.high_after;
}

}  // namespace

int main(int argc, char** argv) try {
    std::size_t count = 0;
    if (argc > 1) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error("cannot read the case file");
        Case test{};
        while (d2d::test::read_case(file, test.low, test.high, test.ticks, test.low_after, test.high_after)) {
            if (!matches(test)) throw std::runtime_error("a case differs from game.exe");
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
    } else {
        for (const auto& test : kCases) assert(matches(test));
        count = std::size(kCases);
    }
    std::printf("OK: %zu darkness timers match game.exe\n", count);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_eclipse_period: %s\n", error.what());
    return 1;
}
