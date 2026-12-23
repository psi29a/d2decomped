// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The order an inventory is saved in: tests/save_item_order_cases.inc is
// FUN_005317b0's own (tools/emu/save_item_order.py). The hands come last,
// the wielded weapon's first, so a dual wielder loads with the same one.
#include <d2s_items.hpp>
#include <items/wear.hpp>
#include <rules.hpp>

#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

namespace {
struct Case { std::vector<int> slots; int wielded; std::vector<int> order; };
const Case kCases[] = {
#include "save_item_order_cases.inc"
};
}  // namespace

int main() try {
    using d2d::d2s::Item;
    d2d::rules::Tables tables;
    tables.types["swor"] = { .equiv = { "weap", "" } };
    tables.types["weap"] = {};
    tables.item_info["lsd"].type = "swor";
    int failures = 0;
    for (const auto& expected : kCases) {
        std::vector<Item> items;
        for (const int slot : expected.slots) {
            Item item;
            item.code = "lsd";
            item.id = int(items.size()) + 1;
            item.location = slot ? d2d::d2s::item_location::kEquipped : d2d::d2s::item_location::kStored;
            item.slot = slot;
            item.wielded = slot != 0 && slot == expected.wielded;
            items.push_back(std::move(item));
        }
        std::vector<int> order;
        for (const auto& item : d2d::rules::save_order(tables, items)) order.push_back(item.id);
        if (order != expected.order) { std::fprintf(stderr, "FAIL: %zu items, wielded %d\n", expected.slots.size(), expected.wielded); ++failures; }
    }
    if (failures) return 1;
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
