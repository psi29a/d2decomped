// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Horadric Cube dropped at the feet (FUN_00563840): its items to the
// inventory in their order, those that don't fit returned to drop.
#include <d2s_items.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    using namespace d2d::rules;
    Tables tables;
    tables.item_info["buc"] = { .width = 2, .height = 2 };
    const auto stored = [](const char* code, int panel, int column, int row, int id) {
        d2d::d2s::Item item;
        item.code = code;
        item.location = d2d::d2s::item_location::kStored;
        item.panel = panel;
        item.column = column;
        item.row = row;
        item.id = id;
        return item;
    };

    // A 3 x 2 inventory with one 1 x 1 item: the first shield fits, the
    // second doesn't, then the gem takes a free cell.
    std::vector<d2d::d2s::Item> items;
    items.push_back(stored("hp1", d2d::d2s::item_panel::kInventory, 2, 0, 1));
    items.push_back(stored("buc", d2d::d2s::item_panel::kCube, 0, 0, 2));
    items.push_back(stored("buc", d2d::d2s::item_panel::kCube, 2, 0, 3));
    items.push_back(stored("gcr", d2d::d2s::item_panel::kCube, 0, 2, 4));
    const auto spilt = empty_cube(tables, items, 3, 2);
    assert(spilt.size() == 1 && spilt[0].id == 3 && spilt[0].panel == 0 && spilt[0].column == 0 && spilt[0].row == 0);
    assert(std::ranges::none_of(items, [](const d2d::d2s::Item& item) { return item.panel == d2d::d2s::item_panel::kCube; }));
    for (const int id : { 1, 2, 4 }) {
        const auto moved = std::ranges::find(items, id, &d2d::d2s::Item::id);
        assert(moved != items.end() && moved->location == d2d::d2s::item_location::kStored && moved->panel == d2d::d2s::item_panel::kInventory);
    }
    const auto shield = std::ranges::find(items, 2, &d2d::d2s::Item::id);
    assert(shield->column == 0 && shield->row == 0);
    const auto gem = std::ranges::find(items, 4, &d2d::d2s::Item::id);
    assert(gem->column == 2 && gem->row == 1);

    // An empty cube moves nothing.
    assert(empty_cube(tables, items, 3, 2).empty() && items.size() == 3);
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cube_empty: %s\n", error.what());
    return 1;
}
