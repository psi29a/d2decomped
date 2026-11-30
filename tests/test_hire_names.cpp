// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A seller's hireling names come from the Normal row whatever the game's
// difficulty: FUN_00575ff0 asks FUN_006564d0 for difficulty 0 (0x575ff6
// push 0). Stock hireling.txt gives every difficulty the same range, so
// the rows here differ to tell them apart.

#include <hire.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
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
    std::printf("OK: hireling names come from the Normal row\n");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hire_names: %s\n", error.what());
    return 1;
}
