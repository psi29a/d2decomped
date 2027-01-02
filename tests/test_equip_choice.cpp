// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// test-includes: apps/d2d
// test-sources: apps/d2d/items/equip_choice.cpp
// Where hold A puts a carried item: an empty slot first, then the one Compare
// shows; shields in the off hand; a two-hander's room; what can't be worn.
#include "items/equip_choice.hpp"

#include <d2s_items.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

using d2d::client::equip_choice;
using d2d::client::worn_beside;
namespace body = d2d::d2s::body_location;

namespace {

d2d::d2s::Item make(int id, const char* code, int slot = 0, int column = 0, int row = 0) {
    d2d::d2s::Item item;
    item.id = id;
    item.code = code;
    item.identified = true;
    item.slot = slot;
    item.location = slot ? d2d::d2s::item_location::kEquipped : d2d::d2s::item_location::kStored;
    item.panel = slot ? 0 : d2d::d2s::item_panel::kInventory;
    item.column = column;
    item.row = row;
    return item;
}

d2d::rules::Tables small_tables() {
    d2d::rules::Tables tables;
    const auto add = [&](const char* code, const char* type, int width, int height, int first, int second) {
        tables.item_info[code] = { .width = width, .height = height, .type = type };
        tables.types[type].body = { first, second };
    };
    add("rin", "ring", 1, 1, body::kRightRing, body::kLeftRing);
    add("cap", "helm", 2, 2, body::kHead, body::kHead);
    add("ssd", "swor", 1, 3, body::kRightArm, body::kLeftArm);
    add("buc", "shie", 2, 2, body::kRightArm, body::kLeftArm);
    add("jav", "jave", 1, 3, body::kRightArm, body::kLeftArm);
    tables.types["jave"].equiv = { "weap", "" };
    tables.item_base["jav"].stackable = true;
    tables.item_base["jav"].max_stack = 60;
    add("hp1", "hpot", 1, 1, 0, 0);
    tables.types["shie"].equiv = { "shld", "" };
    tables.types["shld"];
    tables.types["swor"].equiv = { "weap", "" };
    tables.types["weap"];
    return tables;
}

}  // namespace

int main() try {
    const auto tables = small_tables();
    const d2d::rules::Wearer wearer{ 1, 100, 100, 50 };
    const auto choose = [&](const std::vector<d2d::d2s::Item>& items, int id, int compared = -1, int cols = 10, int rows = 4) {
        return equip_choice(tables, items, id, wearer, 1, cols, rows, compared);
    };

    // Rings: the right hand, then the empty left, then the one Compare shows.
    assert(choose({ make(1, "rin") }, 1).slot == body::kRightRing);
    assert(choose({ make(1, "rin"), make(2, "rin", body::kRightRing) }, 1).slot == body::kLeftRing);
    const std::vector<d2d::d2s::Item> both = { make(1, "rin"), make(2, "rin", body::kRightRing), make(3, "rin", body::kLeftRing) };
    assert(choose(both, 1).slot == body::kRightRing && choose(both, 1).replaces == 2);
    assert(choose(both, 1, 3).slot == body::kLeftRing && choose(both, 1, 3).replaces == 3);
    assert((worn_beside(tables, both, both[0]) == std::vector<int>{ 2, 3 }));

    // A shield goes in the off hand, a sword in the main one, each leaving the other on.
    assert(choose({ make(1, "buc") }, 1).slot == body::kLeftArm);
    assert(choose({ make(1, "buc"), make(2, "ssd", body::kRightArm) }, 1).slot == body::kLeftArm);
    const auto sword = choose({ make(1, "ssd"), make(2, "ssd", body::kRightArm), make(3, "buc", body::kLeftArm) }, 1);
    assert(sword.slot == body::kRightArm && sword.replaces == 2);

    // One slot: replaced; what comes off needs room, the new item's own cells counted.
    assert(choose({ make(1, "cap"), make(2, "cap", body::kHead) }, 1, -1, 2, 2).slot == body::kHead);
    const auto full = choose({ make(1, "rin"), make(2, "cap", 0, 0, 1), make(3, "rin", body::kRightRing), make(4, "rin", body::kLeftRing) }, 1, -1, 2, 3);
    assert(full.slot == body::kRightRing);

    // Not wearable, already worn, or not carried.
    assert(!choose({ make(1, "hp1") }, 1).wearable && choose({ make(1, "hp1") }, 1).slot == -1);
    assert(choose({ make(1, "cap", body::kHead) }, 1).slot == -1 && choose({}, 1).slot == -1);
    auto unknown = make(1, "cap");
    unknown.identified = false;
    assert(choose({ unknown }, 1).wearable && choose({ unknown }, 1).slot == -1 && !choose({ unknown }, 1).no_room);
    // The other set's hands: tried as the hands they become, the set in hand left out of it.
    const std::vector<d2d::d2s::Item> sets = { make(1, "ssd"), make(2, "ssd", body::kRightArm), make(3, "buc", body::kLeftArm), make(4, "ssd", body::kRightArmSwitch) };
    const auto spare = [&](int id, int slot) { return d2d::client::wear_try(tables, sets, id, slot, wearer, 1, 10, 4); };
    assert(spare(1, body::kRightArmSwitch).fits && spare(1, body::kRightArmSwitch).into_hand == 4 && spare(1, body::kRightArm).into_hand == 2);
    assert(spare(3, body::kLeftArmSwitch).fits && spare(3, body::kLeftArmSwitch).into_hand == -1 && !spare(1, body::kHead).fits);
    // A stack joins the one worn, in either set: nothing comes off.
    std::vector<d2d::d2s::Item> stacks = { make(1, "jav"), make(2, "jav", body::kRightArm), make(3, "jav", body::kRightArmSwitch) };
    for (auto& stack : stacks) stack.quantity = 20;
    for (const int slot : { int(body::kRightArm), int(body::kRightArmSwitch) }) {
        const auto joined = d2d::client::wear_try(tables, stacks, 1, slot, wearer, 1, 10, 4);
        assert(joined.fits && joined.came_off == 0 && joined.into_hand == -1);
    }
    std::puts("ok: hold A's slot");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
