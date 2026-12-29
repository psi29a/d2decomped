// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// test-sources: apps/d2d/session/item_reconcile.cpp
// test-includes: apps/d2d
// A joined game moves items locally first (walk.cpp): an item taken into the hand and put down again
// before the host answered the pick-up (0x19 then 0x18) was refused twice, as 0x18's FUN_00560200 places
// only a cursor item (mode 4). Once no item traffic is in flight, each local item the host has nowhere
// takes the place of its own host copy no local item holds, else one of its code; the hand's goes back to the bags.
// A trade hands an offered item over as 0x9d action 5 with header flag 0x20 (FUN_005670e0): it's gone.
// This does not run ClientSession.
#include "session/item_reconcile.hpp"

#include <d2s_items.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

d2d::d2s::Item stored(const std::string& code, int column, int row) {
    d2d::d2s::Item item;
    item.code = code;
    item.location = d2d::d2s::item_location::kStored;
    item.panel = d2d::d2s::item_panel::kInventory;
    item.column = column;
    item.row = row;
    return item;
}

}  // namespace

int main() try {
    using d2d::client::host_match;
    using d2d::client::reconcile_items;
    std::unordered_map<std::uint32_t, d2d::d2s::Item> host{ { 7, stored("hax", 0, 0) }, { 9, stored("rin", 4, 2) }, { 11, stored("rin", 5, 2) } };
    // In step: nothing moves.
    std::vector<d2d::d2s::Item> items{ stored("hax", 0, 0), stored("rin", 4, 2), stored("rin", 5, 2) };
    std::optional<d2d::d2s::Item> held;
    const int in_step = reconcile_items(items, held, host);
    assert(in_step == 0 && items[0].column == 0);
    // Two of one code at one place match one host item each, never both the same.
    std::vector<std::uint32_t> taken{ 9 };
    const auto first = host_match(items[1], host, {});
    const auto second = host_match(items[1], host, taken);
    assert(first == 9 && second == 0);
    // The axe put down at (2, 1) where the host refused it: back to (0, 0).
    items[0].column = 2;
    items[0].row = 1;
    const int axe_back = reconcile_items(items, held, host);
    assert(axe_back == 1 && items[0].column == 0 && items[0].row == 0);
    // A ring at a place the host has none: to the free host ring's place, not the matched one's.
    items[2].column = 8;
    const int ring_back = reconcile_items(items, held, host);
    assert(ring_back == 1 && items[2].column == 5 && items[2].row == 2);
    // The axe still in d2d's hand, the host with it in the grid and nothing on its cursor: back to the bags.
    held = std::move(items[0]);
    items.erase(items.begin());
    const int hand_back = reconcile_items(items, held, host);
    assert(hand_back == 1 && !held && items.back().code == "hax" && items.back().column == 0);
    // The host has it on the cursor too: kept in the hand.
    host[7].location = d2d::d2s::item_location::kCursor;
    held = std::move(items.back());
    items.pop_back();
    const int hand_kept = reconcile_items(items, held, host);
    assert(hand_kept == 0 && held);
    // A local item of a code the host has no spare of stays where it is.
    items.push_back(stored("cap", 1, 3));
    const int no_spare = reconcile_items(items, held, host);
    assert(no_spare == 0 && items.back().column == 1);
    // A cap on the host's trade page (an offer, kept apart) is no place for it either.
    auto offered = stored("cap", 0, 0);
    offered.panel = 2;
    host.emplace(13, std::move(offered));
    const int no_offer = reconcile_items(items, held, host);
    assert(no_offer == 0 && items.back().column == 1);
    // Two rings of one code both astray, d2d's in the other order: each goes back to its own host copy's place.
    auto ring_a = stored("rin", 0, 0);
    ring_a.prefix = 3;
    auto ring_b = stored("rin", 1, 0);
    ring_b.prefix = 5;
    std::unordered_map<std::uint32_t, d2d::d2s::Item> rings{ { 31, ring_a }, { 32, ring_b } };
    ring_a.column = 6;
    ring_b.column = 7;
    std::vector<d2d::d2s::Item> worn_rings{ std::move(ring_b), std::move(ring_a) };
    std::optional<d2d::d2s::Item> none;
    const int both_back = reconcile_items(worn_rings, none, rings);
    assert(both_back == 2 && worn_rings[0].prefix == 5 && worn_rings[0].column == 1 && worn_rings[1].prefix == 3 && worn_rings[1].column == 0);
    // A host place another local item lies on isn't taken: the astray one stays (a 2 x 1 size here).
    std::unordered_map<std::uint32_t, d2d::d2s::Item> one_ring{ { 41, stored("rin", 0, 0) } };
    std::vector<d2d::d2s::Item> crowded{ stored("rin", 6, 0), stored("cap", 1, 0) };
    const auto wide = [](const d2d::d2s::Item& item) { return item.code == "rin" ? std::pair{ 2, 1 } : std::pair{ 1, 1 }; };
    const int blocked = reconcile_items(crowded, none, one_ring, wide);
    assert(blocked == 0 && crowded[0].column == 6);
    crowded[1].column = 3;                                       // the cap moved off: now it goes back
    const int freed = reconcile_items(crowded, none, one_ring, wide);
    assert(freed == 1 && crowded[0].column == 0);
    // Two items swapped where the host refused it, each on the other's host place: both go back at once.
    std::unordered_map<std::uint32_t, d2d::d2s::Item> pair_host{ { 51, stored("hax", 0, 0) }, { 52, stored("cap", 1, 0) } };
    std::vector<d2d::d2s::Item> swapped{ stored("hax", 1, 0), stored("cap", 0, 0) };
    const int unswapped = reconcile_items(swapped, none, pair_host);
    assert(unswapped == 2 && swapped[0].column == 0 && swapped[1].column == 1);
    // 0x9d action 5 of ours: flag 0x20 (a trade's hand-over, FUN_005670e0) frees it, off the offer too;
    // without it, onto the cursor (FUN_004c2c80).
    std::unordered_map<std::uint32_t, d2d::d2s::Item> own{ { 21, stored("amu", 0, 0) } };
    std::vector<d2d::d2s::Item> ours{ stored("amu", 0, 0) };
    ours.back().id = 21;
    std::unordered_map<std::uint32_t, d2d::d2s::Item> theirs{ { 31, stored("rin", 2, 0) } };
    auto given = stored("amu", 0, 0);
    given.flags = 0x20;
    d2d::client::own_item_heard(own, ours, theirs, 21, 5, std::move(given));
    assert(own.empty() && ours.empty() && theirs.size() == 1);
    // The partner's offer taken back out goes off the window's page (FUN_00567400).
    auto withdrawn = stored("rin", 2, 0);
    withdrawn.flags = 0x20;
    d2d::client::own_item_heard(own, ours, theirs, 31, 5, std::move(withdrawn));
    assert(theirs.empty() && own.empty());
    d2d::client::own_item_heard(own, ours, theirs, 22, 5, stored("rin", 1, 1));
    assert(own.at(22).location == d2d::d2s::item_location::kCursor);
    d2d::client::own_item_heard(own, ours, theirs, 23, 6, stored("cap", 0, 0));   // any other action: as sent
    assert(own.at(23).location == d2d::d2s::item_location::kStored);
    // Stock 1.14d reports the replacement in the right hand as wielded
    // without resending the left-hand potion. Only the replacement can be wielded.
    using namespace d2d::d2s::body_location;
    const auto equipped = [](const char* code, int slot) {
        d2d::d2s::Item item;
        item.code = code;
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = slot;
        return item;
    };
    std::unordered_map<std::uint32_t, d2d::d2s::Item> worn;
    using d2d::client::worn_item_heard;
    worn_item_heard(worn, 61, 6, equipped("ops", kRightArm));
    worn_item_heard(worn, 62, 5, equipped("gpm", kLeftArm));
    assert(!worn.at(61).wielded && worn.at(62).wielded);
    worn_item_heard(worn, 61, 6, equipped("ops", kRightArm));
    worn_item_heard(worn, 63, 5, equipped("gpl", kRightArm));
    assert(!worn.contains(61) && !worn.at(62).wielded && worn.at(63).wielded);
    worn_item_heard(worn, 64, 5, equipped("opm", kRightArmSwitch));
    assert(!worn.at(64).wielded && worn.at(63).wielded);
    std::puts("item reconcile ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
