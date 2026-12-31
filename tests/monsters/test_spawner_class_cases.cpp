// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// rules::spawner_class against game.exe's FUN_005e6020 (tools/emu/spawner_class.py).

#include <monsters.hpp>
#include <montypes.hpp>
#include <rules.hpp>

#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <sstream>
#include <string>

namespace {

struct Case { const char* input; const char* answer; };
constexpr Case kCases[] = {
#include "../spawner_class_cases.inc"
};

// The case's region (types: rows 1 .. 13, the first `count` its population's) and the pick on its seed.
std::string answer(const Case& test) {
    int count = 0;
    unsigned mask = 0;
    d2d::rules::Rng seed;
    std::istringstream(test.input) >> count >> mask >> seed.low >> seed.high;
    d2d::rules::Monsters monsters;
    monsters.types.resize(14);
    d2d::rules::Region region;
    region.spawns = std::size_t(count);
    for (int row = 1; row <= 13; ++row) {
        monsters.types[std::size_t(row)].generic_spawn = (mask >> row & 1) != 0;
        region.types.emplace_back(row, 1);
    }
    const int picked = d2d::rules::spawner_class(monsters, region, seed);
    return std::to_string(picked) + " " + std::to_string(seed.low) + " " + std::to_string(seed.high);
}

}

// Every case's pick and seed are game.exe's.
int main() try {
    int differ = 0, total = 0;
    for (const auto& test : kCases) {
        const auto got = answer(test);
        ++total;
        if (got == test.answer) continue;
        if (++differ <= 8) std::printf("%s: d2d %s, game.exe %s\n", test.input, got.c_str(), test.answer);
    }
    std::printf("%d cases, %d differ\n", total, differ);
    return differ ? EXIT_FAILURE : EXIT_SUCCESS;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_spawner_class_cases: %s\n", error.what());
    return EXIT_FAILURE;
}
