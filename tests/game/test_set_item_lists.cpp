// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A set item's own bonus lists switched by its set's worn members, against
// stock 1.14d's FUN_00663a20 run by tools/emu/set_item_lists.py: every add
// func 0..3, own index 0..5 and mask below 0x40 (set_item_lists_cases.inc),
// through game::set_bonus_props. No game data needed.
#include <character.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <vector>

namespace {

struct Case { int add_func, own, mask, lists_on; };

constexpr Case kCases[] = {
#include "set_item_lists_cases.inc"
};

// A worn piece of set 0 whose SetItems row is `row` (its member index).
d2d::d2s::Item worn(int row) {
    d2d::d2s::Item piece{ .code = "cap" };
    piece.quality = 5;
    piece.set_id = row;
    piece.location = d2d::d2s::item_location::kEquipped;
    piece.slot = d2d::d2s::body_location::kFirst;
    return piece;
}

// d2d's lists on for one case (set_lists_worn, FUN_00663a20's rule): the
// item with all five lists, the other members in the mask worn; its own bit
// clear means it isn't counted (flag 0x4000, as FUN_0062a370 leaves it out).
// The rule is asked directly: set_bonus_props shows a flagged worn piece's
// kept lists (FUN_0055dbc0 skips it), not this.
int lists_on(const Case& one) {
    d2d::game::GameData game_data;
    game_data.rules.sets.resize(6);
    for (int row = 0; row < 6; ++row) {
        auto& special = game_data.rules.sets[std::size_t(row)];
        special.set = 0;
        special.member = row;
        special.add_func = one.add_func;
        special.bonus_apart = one.add_func != 0;
    }
    std::vector<d2d::d2s::Item> items{ worn(one.own) };
    auto& own = items.front();
    own.set_lists = 0x1f;
    own.set_list_sizes = { 1, 1, 1, 1, 1 };
    for (int list = 0; list < 5; ++list) own.set_props.push_back({ .stat = list + 1, .value = 1 });
    if (!(one.mask >> one.own & 1)) own.flags |= 0x4000u;
    for (int row = 0; row < 6; ++row)
        if (row != one.own && (one.mask >> row & 1)) items.push_back(worn(row));
    return std::max(d2d::game::set_lists_worn(game_data, items, items.front()), 0) & items.front().set_lists;   // `own` may dangle past the appends
}

}   // namespace

// Checks set_bonus_props against every frozen FUN_00663a20 case; prints the first few that differ.
int main() try {
    int bad = 0;
    for (const auto& one : kCases) {
        const int got = lists_on(one);
        if (got != one.lists_on && ++bad <= 5)
            std::printf("add func %d own %d mask %#x: game %#x d2d %#x\n", one.add_func, one.own, one.mask, one.lists_on, got);
    }
    if (bad) {
        std::printf("FAIL: %d of %zu FUN_00663a20 cases differ\n", bad, std::size(kCases));
        return 1;
    }
    std::printf("OK: %zu FUN_00663a20 cases (a set item's own lists by add func and worn members)\n", std::size(kCases));
    // A piece taken off keeps its lists as last set (FUN_00663cc0 (.., 1, 0) skips FUN_00663a20); one never worn
    // has them made off (flags 0x2040): refresh_set_lists (FUN_0055dbc0's loop) records them while it's worn.
    d2d::game::GameData game_data;
    game_data.rules.sets.resize(2);
    for (int row = 0; row < 2; ++row) {
        auto& special = game_data.rules.sets[std::size_t(row)];
        special.set = 0; special.member = row; special.add_func = 1; special.bonus_apart = true;
    }
    std::vector<d2d::d2s::Item> items{ worn(0), worn(1) };
    auto& own = items.front();
    own.set_lists = 0x1; own.set_list_sizes = { 1 }; own.set_props = { { .stat = 1, .value = 1 } };
    auto fresh = own;                                                       // never worn: off
    fresh.location = d2d::d2s::item_location::kStored;
    if (!d2d::game::set_bonus_props(game_data, items, fresh).empty()) { std::puts("FAIL: a new piece's lists are on"); return 1; }
    d2d::game::refresh_set_lists(game_data, items);                        // worn with member 1: list 0 on
    if (own.set_on != 1 || d2d::game::set_bonus_props(game_data, items, own).size() != 1) { std::puts("FAIL: the worn lists"); return 1; }
    own.location = d2d::d2s::item_location::kStored;                        // taken off: kept
    items.erase(items.begin() + 1);                                         // even with the other member gone
    d2d::game::refresh_set_lists(game_data, items);
    if (d2d::game::set_bonus_props(game_data, items, own).size() != 1) { std::puts("FAIL: a piece taken off lost its lists"); return 1; }
    // FUN_0055dbc0's loop skips a piece with flags 0x100 / 0x4000: its stored lists stay as last set.
    items = { worn(0), worn(1) };
    items.front().set_lists = 0x1; items.front().set_list_sizes = { 1 }; items.front().set_props = { { .stat = 1, .value = 1 } };
    d2d::game::refresh_set_lists(game_data, items);
    items.front().flags |= 0x4000;
    items.erase(items.begin() + 1);                                         // its partner off
    d2d::game::refresh_set_lists(game_data, items);
    if (items.front().set_on != 1 || d2d::game::set_bonus_props(game_data, items, items.front()).size() != 1) { std::puts("FAIL: a flagged piece's lists were redone"); return 1; }
    items.front().flags &= ~0x4000u;
    d2d::game::refresh_set_lists(game_data, items);                        // unflagged: redone, alone now
    if (items.front().set_on != 0) { std::puts("FAIL: an unflagged piece's lists weren't redone"); return 1; }
    // A piece going on gets its lists from what's worn then (FUN_00663cc0 (.., 1, 1), no flag test), however the
    // pass flags it after: worn beside its partner, flagged, its lists are those.
    items = { worn(0), worn(1) };
    items.front().set_lists = 0x1; items.front().set_list_sizes = { 1 }; items.front().set_props = { { .stat = 1, .value = 1 } };
    items.back().lists_worn = true;                                          // the partner was on already
    d2d::game::set_lists_going_on(game_data, items);
    items.front().flags |= 0x4000;                                           // the pass flags it
    d2d::game::refresh_set_lists(game_data, items);
    if (items.front().set_on != 1 || !items.front().lists_worn || d2d::game::set_bonus_props(game_data, items, items.front()).size() != 1) {
        std::puts("FAIL: a piece going on flagged lost its lists"); return 1;
    }
    std::puts("OK: a set piece taken off keeps its lists as last set, a new one's are off; a flagged one's aren't redone; one going on gets them");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_set_item_lists: %s\n", error.what());
    return 1;
}
