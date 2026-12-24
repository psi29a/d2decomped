// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A held item clicked onto a grid (rules::held_on_grid, the client's
// FUN_0048ffe0): by what its footprint covers, a stack it joins (C->S 0x21),
// a cube with room (0x2a) or without (refused), else the put (0x18 / 0x1f).
// Then the host's halves: put_in_cube (FUN_005628c0 -> FUN_0063b950) and
// stack_takes (FUN_0055e7c0 -> FUN_0062c850).
#include "case_input.hpp"

#include <d2s_items.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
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

// tools/emu/held_drop.py's item rules, as its predicate hooks have them: a
// stack joins the same code of these; a filler goes into one of the socketed
// ones (a free socket); a scroll onto the tome of its kind.
constexpr std::array<std::string_view, 3> kStacks{ "key", "tkf", "aqv" };
constexpr std::array<std::string_view, 3> kFillers{ "gcv", "r01", "jew" };
constexpr std::array<std::string_view, 2> kSocketed{ "crs", "lsd" };
constexpr int kTomeMost = 20;
constexpr int kMaxStored = 200, kMaxSide = 32;

bool one_of(std::string_view code, const auto& codes) { return std::ranges::find(codes, code) != codes.end(); }

// An item of the oracle's case: its size into `tables`, the flags its rule needs.
Item case_item(Tables& tables, const std::string& code, int width, int height, int unit, bool tomes_full) {
    tables.item_info[code].width = width;
    tables.item_info[code].height = height;
    if (one_of(code, kFillers)) tables.item_info[code].type = "sock";
    auto& base = tables.item_base[code];
    base.stackable = one_of(code, kStacks);
    base.max_stack = code == "tbk" || code == "ibk" ? kTomeMost : 99;
    Item item;
    item.code = code;
    item.id = unit;
    item.identified = true;
    if (one_of(code, kSocketed)) { item.socketed = true; item.sockets = 1; }
    if (code == "tbk" || code == "ibk") item.quantity = tomes_full ? kTomeMost : 0;
    return item;
}

// One of held_drop.py's cases: what held_on_grid asks for, in the oracle's
// words (`id 18 col row page`, `id 1f target col row`, `id 21 target`, ...,
// `id impossible`, `id none`; a target is its index in the case).
std::string answer(const std::string& line) {
        std::istringstream fields(line);
        int id = 0, page = 0, cols = 0, rows = 0, cube_cols = 0, cube_rows = 0, full = 0, held_width = 0, held_height = 0, col = 0, row = 0, count = 0;
        std::string held_code;
        using d2d::test::read_in;
        if (!read_in(fields, id, 0, d2d::test::kMaxCases) || !read_in(fields, page, 0, 3) || !read_in(fields, cols, 1, kMaxSide)
            || !read_in(fields, rows, 1, kMaxSide) || !read_in(fields, cube_cols, 1, kMaxSide) || !read_in(fields, cube_rows, 1, kMaxSide)
            || !read_in(fields, full, 0, 1) || !(fields >> held_code) || !read_in(fields, held_width, 1, kMaxSide)
            || !read_in(fields, held_height, 1, kMaxSide) || !read_in(fields, col, -kMaxSide, kMaxSide) || !read_in(fields, row, -kMaxSide, kMaxSide)
            || !read_in(fields, count, 0, kMaxStored))
            throw std::invalid_argument("a malformed case line: " + line);
        Tables tables;
        const Item held = case_item(tables, held_code, held_width, held_height, 99, full != 0);
        std::vector<Item> items;
        for (int index = 0; index < count; ++index) {
            std::string code;
            int width = 0, height = 0, item_page = 0, item_col = 0, item_row = 0;
            if (!(fields >> code) || !read_in(fields, width, 1, kMaxSide) || !read_in(fields, height, 1, kMaxSide)
                || !read_in(fields, item_page, 0, 3) || !read_in(fields, item_col, 0, kMaxSide) || !read_in(fields, item_row, 0, kMaxSide))
                throw std::invalid_argument("a malformed case line: " + line);
            auto& item = items.emplace_back(case_item(tables, code, width, height, 100 + index, full != 0));
            item.location = item_location::kStored;
            item.panel = item_page == 3 ? item_panel::kCube : item_panel::kInventory;
            item.column = item_col;
            item.row = item_row;
        }
        const int panel = page == 3 ? item_panel::kCube : item_panel::kInventory;
        const int grid_cols = page == 3 ? cube_cols : cols, grid_rows = page == 3 ? cube_rows : rows;
        const auto drop = held_on_grid(tables, items, held, panel, grid_cols, grid_rows, col, row, cube_cols, cube_rows);
        const std::string case_id = std::to_string(id), target = std::to_string(drop.target - 100);
        switch (drop.kind) {
            case HeldDrop::kPlace:
                if (drop.target < 0) return case_id + " 18 " + std::to_string(col) + " " + std::to_string(row) + " " + std::to_string(page);
                return case_id + " 1f " + target + " " + std::to_string(col) + " " + std::to_string(row);
            case HeldDrop::kStack: return case_id + " 21 " + target;
            case HeldDrop::kSocket: return case_id + " 28 " + target;
            case HeldDrop::kTome: return case_id + " 29 " + target;
            case HeldDrop::kCube: return case_id + " 2a " + target;
            case HeldDrop::kCubeFull: return case_id + " impossible";
            case HeldDrop::kNone: return case_id + " none";
        }
        return case_id + " ?";
}

// --cases FILE: answer() for each line of a held_drop.py case file.
void run_cases(const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    while (std::getline(input, line))
        if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(line).c_str());
}

// game.exe's answers to 1000 of them (tools/emu/held_drop.py inc 1000 11).
struct OracleCase { const char* line; const char* expect; };
constexpr OracleCase kOracleCases[] = {
#include "held_drop_cases.inc"
};

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        run_cases(argv[2]);
        return 0;
    }
    // d2d against game.exe's FUN_0048ffe0 on the frozen cases.
    int wrong = 0;
    for (const auto& oracle_case : kOracleCases)
        if (const auto got = answer(oracle_case.line); got != oracle_case.expect && ++wrong <= 5)
            std::fprintf(stderr, "held_drop case: game.exe '%s', d2d '%s'\n", oracle_case.expect, got.c_str());
    assert(wrong == 0);
    Tables tables;
    tables.item_info["box"] = { .width = 2, .height = 2 };
    tables.item_info["key"] = { .width = 1, .height = 1 };
    tables.item_base["key"] = { .cost = 10, .stackable = true, .max_stack = 12 };
    tables.item_info["hax"] = { .width = 2, .height = 3 };
    tables.item_info["cap"] = { .width = 2, .height = 2 };
    tables.item_info["bar"] = { .width = 3, .height = 1 };
    constexpr int kInv = item_panel::kInventory, kCube = item_panel::kCube;
    constexpr int kCubeCols = 3, kCubeRows = 4;
    constexpr int kInvCols = 10, kInvRows = 4;

    // The inventory: the cube at (0, 0), keys at (2, 0), a cap at (3, 0).
    std::vector<Item> items{ stored("box", 1, kInv, 0, 0), stored("key", 2, kInv, 2, 0), stored("cap", 3, kInv, 3, 0) };
    items[1].quantity = 5;
    Item keys = in_hand("key", 10);
    keys.quantity = 4;
    const Item axe = in_hand("hax", 11);
    const Item bar = in_hand("bar", 12);

    // What lights under it (FUN_00483c50): its own cells green, the one item in the way yellow, or a cube among several; else red.
    const auto lit = [&](const Item& held, int col, int row) {
        const auto place = held_place_on_grid(tables, items, held, kInv, kInvCols, kInvRows, col, row);
        return std::array{ place.kind, place.column, place.row, place.width, place.height };
    };
    assert((lit(axe, 6, 0) == std::array{ HeldPlace::kFits, 6, 0, 2, 3 }));
    assert((lit(axe, 4, 0) == std::array{ HeldPlace::kSwap, 3, 0, 2, 2 }));
    assert((lit(axe, 2, 0) == std::array{ HeldPlace::kBarred, 2, 0, 2, 3 }));      // the keys and the cap
    assert((lit(axe, 1, 0) == std::array{ HeldPlace::kSwap, 0, 0, 2, 2 }));         // the cube and the keys
    assert(lit(axe, -1, 0)[0] == HeldPlace::kNone);

    // Nothing under it: the put (0x18).
    assert(held_on_grid(tables, items, axe, kInv, kInvCols, kInvRows, 5, 0, kCubeCols, kCubeRows).kind == HeldDrop::kPlace);
    // Keys onto the keys: 0x21 with the stack's id (0x490439).
    const auto stack = held_on_grid(tables, items, keys, kInv, kInvCols, kInvRows, 2, 0, kCubeCols, kCubeRows);
    assert(stack.kind == HeldDrop::kStack && stack.target == 2);
    // The axe onto the cube alone: 0x2a with the cube's id (0x4905f2), not the swap it was.
    const auto into = held_on_grid(tables, items, axe, kInv, kInvCols, kInvRows, 0, 0, kCubeCols, kCubeRows);
    assert(into.kind == HeldDrop::kCube && into.target == 1);
    // Over the cube and the keys: FUN_0063b9d0's row read stops at the cube's second cell (the item it
    // counted last), so only the cube counts and takes it.
    const auto both = held_on_grid(tables, items, bar, kInv, kInvCols, kInvRows, 0, 0, kCubeCols, kCubeRows);
    assert(both.kind == HeldDrop::kCube && both.target == 1);
    // Over the cube's right column, the keys and the cap: three counted, FUN_0063bb20's flag 1 finds the cube.
    const auto three = held_on_grid(tables, items, bar, kInv, kInvCols, kInvRows, 1, 0, kCubeCols, kCubeRows);
    assert(three.kind == HeldDrop::kCube && three.target == 1);
    // Over the keys and the cap, no cube: nothing sent (0x4903e8, then FUN_0063b9d0: no fit).
    assert(held_on_grid(tables, items, bar, kInv, kInvCols, kInvRows, 2, 0, kCubeCols, kCubeRows).kind == HeldDrop::kNone);
    // One item that takes nothing: the swap (0x1f) picks it up.
    const auto swap = held_on_grid(tables, items, axe, kInv, kInvCols, kInvRows, 3, 0, kCubeCols, kCubeRows);
    assert(swap.kind == HeldDrop::kPlace && swap.target == 3);
    // Past the grid's right edge: no fit, nothing sent.
    assert(held_on_grid(tables, items, axe, kInv, kInvCols, kInvRows, 9, 0, kCubeCols, kCubeRows).kind == HeldDrop::kNone);

    // A cube with no 2 x 3 spot left: refused, nothing sent (FUN_004cb9c0, 0x13).
    std::vector<Item> full = items;
    full.push_back(stored("key", 20, kCube, 0, 0));
    full.push_back(stored("key", 21, kCube, 1, 1));
    full.push_back(stored("key", 22, kCube, 0, 3));
    const auto refused = held_on_grid(tables, full, axe, kInv, kInvCols, kInvRows, 0, 0, kCubeCols, kCubeRows);
    assert(refused.kind == HeldDrop::kCubeFull && refused.target == 1);
    // ...while a lone key still fits.
    assert(held_on_grid(tables, full, in_hand("key", 13), kInv, kInvCols, kInvRows, 0, 0, kCubeCols, kCubeRows).kind == HeldDrop::kCube);

    // A cube held over the cube's own empty grid: nothing (0x4906cb).
    assert(held_on_grid(tables, items, in_hand("box", 14), kCube, kCubeCols, kCubeRows, 0, 0, kCubeCols, kCubeRows).kind == HeldDrop::kNone);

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
        // Interacting with another player (FUN_005678a0): only a cube on page 0, the inventory (FUN_00628250).
        auto stashed_cube = items;
        stashed_cube[0].panel = item_panel::kStash;
        std::optional<Item> while_trading = axe;
        const bool off_page_0 = !put_in_cube(tables, stashed_cube, while_trading, 1, kCubeCols, kCubeRows, true);
        assert(off_page_0 && while_trading);
        auto carried_cube = items;
        std::optional<Item> from_inventory = axe;
        const bool on_page_0 = put_in_cube(tables, carried_cube, from_inventory, 1, kCubeCols, kCubeRows, true);
        assert(on_page_0 && !from_inventory);
        std::optional<Item> not_trading = axe;
        const bool stash_cube = put_in_cube(tables, stashed_cube, not_trading, 1, kCubeCols, kCubeRows);
        assert(stash_cube && !not_trading);                          // the stash's cube otherwise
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
