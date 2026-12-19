// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// An ear's price (FUN_0062efb0, its flag 0x10000 branch): the item's cost
// times the ear's level, the item data's +0x48 byte (FUN_006283a0 at
// 0x62f0dd), before the NPC multipliers. No game data: the ear typed in.

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <item_price.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::rules;
using d2d::d2s::Item;

int main() try {
    Tables tables;
    auto& smith = tables.npc_prices["Charsi"];
    smith.sell = 256;
    smith.max_buy = { 100000, 100000, 100000 };
    tables.types["play"] = {};
    tables.item_info["ear"] = { .type = "play", .kind = 3 };
    tables.item_base["ear"] = { .cost = 7 };
    const d2d::d2s::Header header;

    Item ear;
    ear.code = "ear";
    ear.identified = true;
    ear.flags = 0x10000;
    ear.ear_level = 42;
    const int levelled = item_price(tables, ear, "Charsi", false, header);

    Item plain = ear;
    plain.flags = 0;
    const int unlevelled = item_price(tables, plain, "Charsi", false, header);
    assert(unlevelled == 7);
    assert(levelled == 7 * 42);

    ear.ear_level = 1;
    assert(item_price(tables, ear, "Charsi", false, header) == unlevelled);
    std::puts("test_ear_price: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ear_price: %s\n", error.what());
    return 1;
}
