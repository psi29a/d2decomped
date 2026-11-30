// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Flavie's chat: the block one run of FUN_00596a90 sends and the player's
// seed after, frozen from tools/emu/flavie_talk.py (a talk runs the hook
// twice: quest records 7 and 25 both carry it). With a file of the
// oracle's `game` lines, checks those instead.

#include <case_input.hpp>
#include <quests.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>

namespace {

struct Case { int game_bit, open, bit0, bit13, bit1; std::uint32_t low, high; int block; std::uint32_t low_after, high_after; };

constexpr Case kCases[] = {
#include "flavie_talk_cases.inc"
};

bool matches(const Case& test) {
    d2d::rules::Rng player_seed{ test.low };
    player_seed.high = test.high;
    const bool warn = test.game_bit == 0 && test.open != 0 && test.bit0 == 0 && test.bit13 == 0 && test.bit1 == 0;
    const int block = d2d::rules::flavie_block(warn, player_seed);
    return block == test.block && player_seed.low == test.low_after && player_seed.high == test.high_after;
}

}  // namespace

int main(int argc, char** argv) try {
    std::size_t count = 0;
    if (argc > 1) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error("cannot read the case file");
        Case test{};
        while (d2d::test::read_case(file, test.game_bit, test.open, test.bit0, test.bit13, test.bit1, test.low, test.high, test.block, test.low_after, test.high_after)) {
            if (!matches(test)) throw std::runtime_error("a case differs from game.exe");
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
    } else {
        for (const auto& test : kCases) assert(matches(test));
        count = std::size(kCases);
    }
    std::printf("OK: %zu of Flavie's chat rolls match game.exe\n", count);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_flavie_talk: %s\n", error.what());
    return 1;
}
