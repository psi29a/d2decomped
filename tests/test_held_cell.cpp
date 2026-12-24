// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The cell the item in hand goes to against game.exe's (held_cell_cases.inc: tools/emu/held_cell.py inc).
#include <held_cell.hpp>

#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { int offset, box, size, cells, art, cell, hovered; };
constexpr Case kCases[] = {
#include "held_cell_cases.inc"
};

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& row : kCases)
        if (const int cell = d2d::rules::held_cell(row.offset, row.box, row.size, row.cells, row.art); cell != row.cell) {
            std::printf("%d into a grid of %d, an item of %d: %d, theirs %d\n", row.offset, row.cells, row.size, cell, row.cell);
            ++wrong;
        }
    std::printf("test_held_cell: %zu cells, %d differ\n", std::size(kCases), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_held_cell: %s\n", error.what());
    return 1;
}
