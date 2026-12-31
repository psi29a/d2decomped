// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Find Potion's potion (FUN_005d8100) as game.exe 1.14d picks it, every level and difficulty:
// tests/find_potion_cases.inc is tools/emu/find_potion.py's answers from game.exe's own code.

#include <case_input.hpp>
#include <drink.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>

namespace {

constexpr const char* kOracleCases[] = {
#include "find_potion_cases.inc"
};

}   // namespace

// Replays every case through rules::find_potion and counts the differences.
int main() try {
    int checked = 0;
    for (const char* text : kOracleCases) {
        std::istringstream fields{ text };
        int level = 0, difficulty = 0, mana = 0, rejuv = 0;
        std::uint32_t low = 0, high = 0, want_low = 0, want_high = 0;
        std::string want;
        const bool parsed = d2d::test::read_in(fields, level, 1, 136) && d2d::test::read_in(fields, difficulty, 0, 2)
                         && bool(fields >> low >> high) && d2d::test::read_in(fields, mana, 0, 100)
                         && d2d::test::read_in(fields, rejuv, 0, 100) && bool(fields >> want >> want_low >> want_high);
        assert(parsed);
        // Fight's Find Potion: one rand(100) on the barbarian's seed, then the table.
        d2d::rules::Rng seed{ low };
        seed.high = high;
        const std::string got = d2d::rules::find_potion(level, difficulty, int(seed.next() % 100), mana, rejuv);
        if (got != want || seed.low != want_low || seed.high != want_high) {
            std::printf("%s: d2d %s %u %u\n", text, got.c_str(), seed.low, seed.high);
            return 1;
        }
        ++checked;
    }
    std::printf("test_find_potion: %d cases match game.exe\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_find_potion: %s\n", error.what());
    return 1;
}
