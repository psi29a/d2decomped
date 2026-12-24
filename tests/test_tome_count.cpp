// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A player's scroll and tome counts (rules/items/tome_count.hpp) against
// stock 1.14d's own, run by tools/emu/tome_count.py: 400 cases each of
// FUN_0055c110 (an item in or out), FUN_0055c070 (a delta), FUN_0055f9c0
// (to 0), FUN_0055e0d0 (one read), FUN_0055f5d0 (the affixes the same) and
// FUN_0055fa40 (the rebuild's zeroes and adds). Then the load's places
// (FUN_00531040) and the Books row's skills (FUN_0055bff0).
#include <rules.hpp>
#include <tome_count.hpp>

#include <d2s_items.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <iterator>
#include <optional>
#include <string>
#include <vector>

namespace {

struct Row {
    int function;
    int inputs[16];
    int out[4];
};

const Row kRows[] = {
#include "tome_count_cases.inc"
};

using d2d::d2s::Item;
using d2d::rules::TomeChange;
using d2d::rules::TomeCounts;

d2d::rules::Tables tables_of() {
    d2d::rules::Tables tables;
    tables.item_info["tsc"].type = "scro";
    tables.item_info["isc"].type = "scro";
    tables.item_info["tbk"].type = "book";
    tables.item_info["ibk"].type = "book";
    tables.item_info["hp1"].type = "hpot";
    return tables;
}

// An item whose skill (FUN_0055bff0's answer) is `skill`: a tome or a scroll
// on Books row 0, or a potion for -1.
Item feeding(d2d::rules::Tables& tables, int skill, bool book, int quantity) {
    Item item;
    item.code = skill < 0 ? "hp1" : book ? "tbk" : "tsc";
    item.tome = skill < 0 ? -1 : 0;
    item.quantity = quantity;
    tables.book_skills = { { skill, skill } };
    return item;
}

int changed_count(const std::optional<TomeChange>& change, int count) { return change ? change->count : count; }

bool same(const Row& row, std::initializer_list<int> got) {
    std::size_t index = 0;
    for (const int value : got)
        if (row.out[index++] != value) return false;
    return true;
}

bool check_row(const Row& row) {
    auto tables = tables_of();
    TomeCounts counts;
    const int* inputs = row.inputs;
    switch (row.function) {
    case 0: {   // skill, quantity, book, add, entry, count, left, right
        auto item = feeding(tables, inputs[0], inputs[2] != 0, inputs[1]);
        if (inputs[4]) counts.set(inputs[0], inputs[5]);
        const auto change = d2d::rules::tome_update(tables, counts, item, inputs[3] != 0);
        return same(row, { change ? 1 : 0, changed_count(change, inputs[5]), change && change->clear_left && inputs[6] ? 1 : 0,
                           change && change->clear_right && inputs[7] ? 1 : 0 });
    }
    case 1: {   // skill, entry, count, delta
        auto item = feeding(tables, inputs[0], false, 0);
        if (inputs[1]) counts.set(inputs[0], inputs[2]);
        const auto change = d2d::rules::tome_delta(tables, counts, item, inputs[3]);
        return same(row, { changed_count(change, inputs[2]), change ? 1 : 0 });
    }
    case 2: {   // skill, count
        auto item = feeding(tables, inputs[0], false, 0);
        counts.set(inputs[0], inputs[1]);
        const auto change = d2d::rules::tome_zero(tables, counts, item);
        return same(row, { changed_count(change, inputs[1]), change ? 1 : 0 });
    }
    case 3: {   // count, right
        constexpr int kSkill = 219;
        counts.set(kSkill, inputs[0]);
        const auto change = d2d::rules::tome_used(counts, kSkill);
        return same(row, { changed_count(change, inputs[0]), change && change->clear_right && inputs[1] ? 1 : 0 });
    }
    case 4: {   // two items' prefixes, suffixes and automagic
        const auto rare = [&](int first) {
            Item item;
            item.quality = 6;
            for (std::size_t slot = 0; slot < 3; ++slot) {
                item.affixes[slot * 2] = inputs[std::size_t(first) + slot];
                item.affixes[slot * 2 + 1] = inputs[std::size_t(first) + 3 + slot];
            }
            item.class_affix = inputs[first + 6];
            return item;
        };
        return same(row, { d2d::rules::same_affixes(rare(0), rare(7)) ? 1 : 0 });
    }
    case 5: {   // n, modes, pages: each item its own skill, 100 + its place
        std::vector<Item> items;
        for (int place = 0; place < inputs[0]; ++place) {
            Item& item = items.emplace_back();
            item.code = "tsc";
            item.tome = place;
            tables.book_skills.emplace_back(100 + place, 200 + place);
            const int mode = inputs[1 + place], page = inputs[7 + place];
            item.location = mode == 0 ? d2d::d2s::item_location::kStored : mode == 1 ? d2d::d2s::item_location::kEquipped : d2d::d2s::item_location::kBelt;
            item.panel = mode == 0 ? page + 1 : 0;
            counts.set(100 + place, 5);
        }
        int zeroed = 0, added = 0;
        for (const auto& change : d2d::rules::tome_rebuild(tables, counts, items))
            (change.count == 0 ? zeroed : added) |= 1 << (change.skill - 100);
        return same(row, { zeroed, added });
    }
    default: return false;
    }
}

void check_oracle() {
    for (std::size_t index = 0; index < std::size(kRows); ++index)
        if (!check_row(kRows[index])) {
            std::fprintf(stderr, "test_tome_count: row %zu (function %d) differs from game.exe\n", index, kRows[index].function);
            assert(false);
        }
}

// FUN_00531040: the stash's page and the cursor add nothing; the cube, the
// belt and the bags do.
void check_load() {
    auto tables = tables_of();
    tables.book_skills = { { 217, 218 }, { 219, 220 } };
    const auto stored = [](const char* code, int tome, int quantity, int location, int grid) {
        Item item;
        item.code = code;
        item.tome = tome;
        item.quantity = quantity;
        item.location = location;
        item.panel = grid;
        return item;
    };
    using namespace d2d::d2s::item_location;
    namespace panel = d2d::d2s::item_panel;
    const std::vector<Item> items = {
        stored("tbk", 1, 12, kStored, panel::kInventory), stored("tbk", 1, 20, kStored, panel::kStash), stored("tbk", 1, 3, kStored, panel::kCube),
        stored("tsc", 1, -1, kBelt, 0), stored("tsc", 1, -1, kCursor, 0), stored("ibk", 0, 0, kStored, panel::kInventory),
    };
    const auto counts = d2d::rules::tome_load(tables, items);
    assert(counts.count(220) == 15);
    assert(counts.count(219) == 1);
    assert(counts.has(218) && counts.count(218) == 0);         // an empty tome adds nothing (0x55c13e); its entry is there (FUN_00647ee0)
    assert(counts.has(217) && counts.count(217) == 0);
    assert(d2d::rules::tome_skill(tables, items[0]) == 220);
    assert(d2d::rules::tome_skill(tables, items[3]) == 219);
    assert(d2d::rules::tome_skill(tables, stored("tsc", 2, 1, kStored, panel::kInventory)) == -1);   // past books.txt
    assert(d2d::rules::tome_skill(tables, stored("hp1", 1, 1, kStored, panel::kInventory)) == -1);
}

// FUN_0055f6e0: the quantity and the count go up together.
void check_fill() {
    auto tables = tables_of();
    tables.book_skills = { { 219, 220 } };
    Item tome;
    tome.code = "tbk";
    tome.tome = 0;
    tome.quantity = 4;
    TomeCounts counts;
    counts.set(220, 4);
    const auto change = d2d::rules::tome_fill(tables, counts, tome, 3);
    assert(change && change->count == 7 && tome.quantity == 7);

    // An empty tome loaded, then filled: its entry was there at 0.
    tome.quantity = 0;
    tome.location = d2d::d2s::item_location::kStored;
    tome.panel = d2d::d2s::item_panel::kInventory;
    auto loaded = d2d::rules::tome_load(tables, { tome });
    const auto refill = d2d::rules::tome_fill(tables, loaded, tome, 2);
    assert(refill && refill->count == 2 && loaded.count(220) == 2);
}

// FUN_00576e40: a tome sold takes its charges off the count, a scroll one; at 0 the right hand alone is asked.
void check_sold() {
    auto tables = tables_of();
    TomeCounts counts;
    counts.set(220, 7);
    Item tome = feeding(tables, 220, true, 5);
    const auto sold = d2d::rules::tome_sold(tables, counts, tome);
    assert(sold && sold->count == 2 && !sold->clear_left && !sold->clear_right && counts.count(220) == 2);
    tome.quantity = 0;
    const auto empty = d2d::rules::tome_sold(tables, counts, tome);
    assert(empty && empty->count == 2);
    counts.set(220, 1);
    const Item scroll = feeding(tables, 220, false, 0);
    const auto last = d2d::rules::tome_sold(tables, counts, scroll);
    assert(last && last->count == 0 && !last->clear_left && last->clear_right);
}

}  // namespace

int main() try {
    check_oracle();
    check_sold();
    check_load();
    check_fill();
    std::printf("OK: %zu tome count cases match game.exe\n", std::size(kRows));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_tome_count: %s\n", error.what());
    return 1;
}
