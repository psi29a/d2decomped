// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A belt column dropping after a box empties (rules/items/belt_column.hpp)
// against stock 1.14d's FUN_0055edc0, run by tools/emu/belt_column.py:
// 608 cases (each box and three past the belt, every occupancy of its
// column). Then the same on a belt's items, and a drink over a gap.
#include <belt_column.hpp>
#include <drink.hpp>
#include <rules.hpp>

#include <d2s_items.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

struct Row {
    std::uint32_t index;
    std::uint32_t occupied;
    int moves[3][2];
};

const Row kRows[] = {
#include "belt_column_cases.inc"
};

using d2d::d2s::Item;

void check_oracle() {
    for (const auto& row : kRows) {
        std::vector<std::pair<int, int>> want;
        for (const auto& move : row.moves)
            if (move[0] >= 0) want.emplace_back(move[0], move[1]);
        if (d2d::rules::belt_column_moves(row.index, row.occupied) != want) {
            std::fprintf(stderr, "index %u occupied %u\n", row.index, row.occupied);
            throw std::runtime_error("belt_column_moves differs from game.exe");
        }
    }
}

Item in_belt(const char* code, int box) {
    Item item;
    item.code = code;
    item.location = d2d::d2s::item_location::kBelt;
    item.column = box;
    return item;
}

Item stored(const char* code, int column) {
    Item item;
    item.code = code;
    item.location = d2d::d2s::item_location::kStored;
    item.panel = d2d::d2s::item_panel::kInventory;
    item.column = column;
    return item;
}

// Column 1 with boxes 1 and 9 full and 5 empty: lifting box 1 packs 9
// down to 1, not to 5. Other columns and grid items stay.
void check_items() {
    std::vector<Item> items{ in_belt("hp1", 9), in_belt("mp1", 2), stored("hp1", 5), in_belt("rvs", 13) };
    d2d::rules::belt_column_drop(items, 1);
    assert(items[0].column == 1 && items[3].column == 5);
    assert(items[1].column == 2 && items[2].column == 5 && items[2].location == d2d::d2s::item_location::kStored);

    // Nothing in the box's column, or no box at all: nothing moves.
    d2d::rules::belt_column_drop(items, 3);
    d2d::rules::belt_column_drop(items, -1);
    assert(items[0].column == 1 && items[1].column == 2 && items[3].column == 5);
}

// A drink from the bottom with a gap above it (boxes 0 and 8 full): the
// one at 8 comes down to 0 (FUN_00562390 -> FUN_0055edc0).
void check_drink() {
    d2d::rules::Tables tables;
    tables.potions["hp1"] = { .life = 30, .ticks = 192 };
    std::vector<Item> items{ in_belt("hp1", 0), in_belt("hp1", 8) };
    const std::string drunk = d2d::rules::drink_belt(tables, items, 0);
    assert(drunk == "hp1");
    assert(items.size() == 1 && items[0].column == 0);
}

}  // namespace

int main() try {
    check_oracle();
    check_items();
    check_drink();
    std::printf("OK: %zu belt column cases match game.exe\n", std::size(kRows));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_belt_column: %s\n", error.what());
    return 1;
}
