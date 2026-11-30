// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A seller's hireling names come from the Normal row whatever the game's
// difficulty: FUN_00575ff0 asks FUN_006564d0 for difficulty 0 (0x575ff6
// push 0). Stock hireling.txt gives every difficulty the same range, so
// the rows here differ to tell them apart. The cases are frozen from
// tools/emu/hire_names.py, which runs FUN_00575ff0 on the same made-up
// table (each act's Hell row first); with a file of its `game` lines,
// checks those instead.

#include <case_input.hpp>
#include <hire.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>

namespace {

struct Case { int expansion, act, names; };

constexpr Case kCases[] = {
#include "hire_names_cases.inc"
};

// hire_names.py's table: per version and act, Hell, Nightmare, Normal, each
// with act * 10 + difficulty names (+ 50 for LoD).
d2d::rules::Tables oracle_table() {
    d2d::rules::Tables tables;
    for (const int version : { 100, 0 })
        for (int act = 1; act <= 3; ++act)
            for (int difficulty = 3; difficulty >= 1; --difficulty) {
                auto& row = tables.hirelings.emplace_back();
                row.version = version;
                row.act = act;
                row.difficulty = difficulty;
                row.names = act * 10 + difficulty + (version ? 50 : 0);
            }
    return tables;
}

// game.exe's -1 (no row) is d2d's 0.
bool matches(const d2d::rules::Tables& tables, const Case& test) {
    return d2d::rules::hire_names(tables, test.expansion != 0, test.act - 1) == (test.names < 0 ? 0 : test.names);
}

}  // namespace

int main(int argc, char** argv) try {
    d2d::rules::Tables tables;
    for (const int version : { 0, 100 })
        for (int difficulty = 1; difficulty <= 3; ++difficulty) {
            auto& row = tables.hirelings.emplace_back();
            row.version = version;
            row.act = 2;
            row.difficulty = difficulty;
            row.names = 10 * difficulty + version;
        }
    assert(d2d::rules::hire_names(tables, true, 1) == 110);    // Act 2, LoD: the Normal row's
    assert(d2d::rules::hire_names(tables, false, 1) == 10);    // classic
    assert(d2d::rules::hire_names(tables, true, 0) == 0);      // no Act 1 seller row
    const auto oracle = oracle_table();
    std::size_t count = 0;
    if (argc > 1) {
        std::ifstream file(argv[1]);
        if (!file) throw std::runtime_error("cannot read the case file");
        Case test{};
        while (d2d::test::read_case(file, test.expansion, test.act, test.names)) {
            if (!matches(oracle, test)) throw std::runtime_error("a case differs from game.exe");
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
    } else {
        for (const auto& test : kCases) assert(matches(oracle, test));
        count = std::size(kCases);
    }
    std::printf("OK: hireling names come from the Normal row (%zu cases from game.exe)\n", count);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hire_names: %s\n", error.what());
    return 1;
}
