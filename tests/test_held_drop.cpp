// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A held item clicked onto a grid (rules::held_on_grid, the client's
// FUN_0048ffe0): by what its footprint covers, a stack it joins (C->S 0x21),
// a cube with room (0x2a) or without (refused), else the put (0x18 / 0x1f).
// Then the host's halves: put_in_cube (FUN_005628c0 -> FUN_0063b950) and
// stack_takes (FUN_0055e7c0 -> FUN_0062c850).
#include <d2s_items.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <optional>
#include <vector>

using namespace d2d::rules;
using d2d::d2s::Item;
namespace item_location = d2d::d2s::item_location;
namespace item_panel = d2d::d2s::item_panel;

namespace {

constexpr int kCursor = 4;   // item mode 4

Item stored(const char* code, int unit, int panel, int column, int row) {
    Item item;
    item.code = code;
    item.id = unit;
    item.location = item_location::kStored;
    item.panel = panel;
    item.column = column;
    item.row = row;
    return item;
}

Item in_hand(const char* code, int unit) {
    Item item;
    item.code = code;
    item.id = unit;
    item.location = kCursor;
    return item;
}

}  // namespace

int main() try {
    Tables tables;
    tables.item_info["box"] = { .width = 2, .height = 2 };
    tables.item_info["key"] = { .width = 1, .height = 1 };
    tables.item_base["key"] = { .cost = 10, .stackable = true, .max_stack = 12 };
    tables.item_info["hax"] = { .width = 2, .height = 3 };
    tables.item_info["cap"] = { .width = 2, .height = 2 };
    tables.item_info["bar"] = { .width = 3, .height = 1 };
    constexpr int kInv = item_panel::kInventory, kCube = item_panel::kCube;
    constexpr int kCubeCols = 3, kCubeRows = 4;

    // The inventory: the cube at (0, 0), keys at (2, 0), a cap at (3, 0).
    std::vector<Item> items{ stored("box", 1, kInv, 0, 0), stored("key", 2, kInv, 2, 0), stored("cap", 3, kInv, 3, 0) };
    items[1].quantity = 5;
    Item keys = in_hand("key", 10);
    keys.quantity = 4;
    const Item axe = in_hand("hax", 11);
    const Item bar = in_hand("bar", 12);

    // Nothing under it: the put (0x18).
    assert(held_on_grid(tables, items, axe, kInv, 5, 0, kCubeCols, kCubeRows).kind == HeldDrop::kPlace);
    // Keys onto the keys: 0x21 with the stack's id (0x490439).
    const auto stack = held_on_grid(tables, items, keys, kInv, 2, 0, kCubeCols, kCubeRows);
    assert(stack.kind == HeldDrop::kStack && stack.target == 2);
    // The axe onto the cube alone: 0x2a with the cube's id (0x4905f2), not the swap it was.
    const auto into = held_on_grid(tables, items, axe, kInv, 0, 0, kCubeCols, kCubeRows);
    assert(into.kind == HeldDrop::kCube && into.target == 1);
    // Over the cube and the keys at once: the cube still takes it (FUN_0063bb20's flag 1, 0x4903c2).
    const auto both = held_on_grid(tables, items, bar, kInv, 0, 0, kCubeCols, kCubeRows);
    assert(both.kind == HeldDrop::kCube && both.target == 1);
    // Over the keys and the cap, no cube: no swap of two (0x4903e8); the put, which the host refuses.
    assert(held_on_grid(tables, items, bar, kInv, 2, 0, kCubeCols, kCubeRows).kind == HeldDrop::kPlace);
    // One item that takes nothing: the swap (0x1f).
    assert(held_on_grid(tables, items, axe, kInv, 3, 0, kCubeCols, kCubeRows).kind == HeldDrop::kPlace);

    // A cube with no 2 x 3 spot left: refused, nothing sent (FUN_004cb9c0, 0x13).
    std::vector<Item> full = items;
    full.push_back(stored("key", 20, kCube, 0, 0));
    full.push_back(stored("key", 21, kCube, 1, 1));
    full.push_back(stored("key", 22, kCube, 0, 3));
    const auto refused = held_on_grid(tables, full, axe, kInv, 0, 0, kCubeCols, kCubeRows);
    assert(refused.kind == HeldDrop::kCubeFull && refused.target == 1);
    // ...while a lone key still fits.
    assert(held_on_grid(tables, full, in_hand("key", 13), kInv, 0, 0, kCubeCols, kCubeRows).kind == HeldDrop::kCube);

    // A cube held over the cube's own empty grid: nothing (0x4906cb).
    assert(held_on_grid(tables, items, in_hand("box", 14), kCube, 0, 0, kCubeCols, kCubeRows).kind == HeldDrop::kNone);

    // The host: into the cube's best fit (a player's grid: the most sides touching, the first of them).
    {
        auto carried = items;
        std::optional<Item> held = axe;
        const bool went_in = put_in_cube(tables, carried, held, 1, kCubeCols, kCubeRows);
        assert(went_in);
        assert(!held && carried.back().id == 11 && carried.back().location == item_location::kStored && carried.back().panel == kCube);
        assert(carried.back().column == 0 && carried.back().row == 0);
        std::optional<Item> second = axe;
        const bool no_room = !put_in_cube(tables, carried, second, 1, kCubeCols, kCubeRows);
        assert(no_room && second);                                    // no 2 x 3 spot left: still in hand
        std::optional<Item> onto_cap = axe;
        const bool not_a_cube = !put_in_cube(tables, carried, onto_cap, 3, kCubeCols, kCubeRows);
        assert(not_a_cube && onto_cap);                               // not a `box `
        auto worn_cube = items;
        worn_cube[0].location = item_location::kEquipped;
        std::optional<Item> onto_worn = axe;
        const bool not_stored = !put_in_cube(tables, worn_cube, onto_worn, 1, kCubeCols, kCubeRows);
        assert(not_stored && onto_worn);                              // stored (mode 0) only
    }
    // stack_takes: the held base Stackable, and stacks_with.
    assert(stack_takes(tables, keys, items[1]));
    assert(!stack_takes(tables, keys, items[2]));
    assert(!stack_takes(tables, in_hand("cap", 15), items[2]));   // a cap's base isn't Stackable

    // put_back_held: the host's cursor pick-up wins (FUN_004c2650 -> FUN_0063c180, 0x4c26cc); what a
    // joined d2d moved into the hand meanwhile goes back where the host has it.
    {
        auto carried = items;
        std::optional<Item> held = in_hand("hax", 16);            // a body swap rewrote its fields: stored, (0, 0)
        held->location = item_location::kStored;
        Item host_copy = stored("hax", 16, kInv, 0, 0);
        host_copy.location = item_location::kEquipped;
        host_copy.slot = 4;                                       // the host still has it in the right hand
        put_back_held(carried, held, &host_copy);
        assert(!held && carried.size() == items.size() + 1);
        assert(carried.back().id == 16 && carried.back().location == item_location::kEquipped && carried.back().slot == 4);
        std::optional<Item> own_spot = stored("key", 17, kInv, 9, 3);   // no host copy: its own fields
        own_spot->quantity = 2;
        put_back_held(carried, own_spot, nullptr);
        assert(!own_spot && carried.back().id == 17 && carried.back().panel == kInv && carried.back().column == 9 && carried.back().row == 3);
        assert(carried.back().quantity == 2);                     // only the spot changes
        std::optional<Item> empty_hand;
        const auto before = carried.size();
        put_back_held(carried, empty_hand, &host_copy);
        assert(carried.size() == before);
    }
    std::puts("ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
