// SPDX-License-Identifier: GPL-3.0-or-later
#include "tome_count.hpp"

#include "item_price.hpp"
#include "rules.hpp"
#include "wear.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <initializer_list>
#include <optional>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::rules {

int TomeCounts::count(int skill) const {
    const auto found = std::ranges::find(entries, skill, &std::pair<int, int>::first);
    return found != entries.end() ? found->second : 0;
}

bool TomeCounts::has(int skill) const { return std::ranges::contains(entries, skill, &std::pair<int, int>::first); }

void TomeCounts::set(int skill, int value) {
    const auto found = std::ranges::find(entries, skill, &std::pair<int, int>::first);
    if (found != entries.end()) found->second = value;
    else entries.emplace_back(skill, value);
}

namespace {

// Stat 0x46 (quantity) as FUN_00625480 reads it: an item without one, 0.
int quantity_stat(const d2d::d2s::Item& item) { return std::max(item.quantity, 0); }

bool of_type(const Tables& tables, const d2d::d2s::Item& item, std::string_view type) {
    const auto* info = info_of(tables, item);
    return info && type_is(tables, info->type, type);
}

// A save panel as game.exe's page (FUN_00628250): the inventory 0, the
// cube 3, the stash 4.
int page_of(const d2d::d2s::Item& item) { return item.panel - 1; }

constexpr int kStashPage = 4;

}  // namespace

// FUN_0055bff0: ItemTypes 0x16 (scro) or 0x12 (book), else -1. The Books
// row is magic suffix slot 0 (FUN_00627f80, where a scroll or tome keeps
// it: d2d's Item::tome); FUN_006374b0 has no record for -1 or a row past
// the count (books.txt is loaded by FUN_00637320: scrollskill at +8,
// bookskill at +0xc). A scroll takes ScrollSkill, else a book BookSkill;
// the scroll test comes first.
// 0x55e050: Books.txt's skill of a book, else of a scroll.
int tome_skill(const Tables& tables, const d2d::d2s::Item& item) {
    const bool scroll = of_type(tables, item, "scro");
    if (!scroll && !of_type(tables, item, "book")) return -1;
    if (item.tome < 0 || std::size_t(item.tome) >= tables.book_skills.size()) return -1;
    const auto& [scroll_skill, book_skill] = tables.book_skills[std::size_t(item.tome)];
    return scroll ? scroll_skill : book_skill;
}

// FUN_0055c110 (EAX item, EDI player, stack add): the item's contribution
// is its quantity (stat 0x46); one of 0 is 1, but a book's (ItemTypes
// 0x12) is nothing (0x55c13e: an empty tome adds or takes nothing). Its
// skill's entry (FUN_006439b0, owner -1) takes it on, or loses it with 0
// the floor (0x55c1d7). The count is set (FUN_00645120) and sent (S->C
// 0x22, FUN_0053c520). At 0 each hand on that entry goes to Attack: the
// left (FUN_00620190, 0x55c229 with EDX 1), then the right (FUN_006201d0,
// EDX 0).
// Its no-entry branches (learn at 0x55c176, fatal 0x230) can't run with
// 1.14d's tables: stubs.md.
std::optional<TomeChange> tome_update(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item, bool add) {
    const int skill = tome_skill(tables, item);
    if (skill < 0) return std::nullopt;
    int contribution = quantity_stat(item);
    if (contribution == 0) {
        if (of_type(tables, item, "book")) return std::nullopt;
        contribution = 1;
    }
    if (!add && !counts.has(skill)) return std::nullopt;
    const int count = add ? counts.count(skill) + contribution : std::max(counts.count(skill) - contribution, 0);
    counts.set(skill, count);
    return TomeChange{ skill, count, count == 0, count == 0 };
}

// FUN_0055c070 (EAX item, EDI player, stack delta): fatal on a null player
// (0x202) or item (0x203); an item without a skill, or a player without
// its entry, changes nothing. The count takes `delta` as is (0x55c0cc:
// no floor, no hand cleared) and is sent.
std::optional<TomeChange> tome_delta(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item, int delta) {
    const int skill = tome_skill(tables, item);
    if (skill < 0 || !counts.has(skill)) return std::nullopt;
    const int count = counts.count(skill) + delta;
    counts.set(skill, count);
    return TomeChange{ skill, count };
}

// FUN_0055f6e0 (EDX player, stack item and amount): stat 0x46 up by
// `amount` (FUN_006272b0, no cap), sent (FUN_0053d130, line 0x18e0), then
// FUN_0055c070 with the same amount.
std::optional<TomeChange> tome_fill(const Tables& tables, TomeCounts& counts, d2d::d2s::Item& tome, int amount) {
    tome.quantity = quantity_stat(tome) + amount;
    return tome_delta(tables, counts, tome, amount);
}

// FUN_0055f9c0 (ECX player, EDX item): an item with a skill sets its
// entry's count to 0 and sends it (line 0x1962), the kind byte the
// player's unit type. No hand is cleared.
// With no entry it asserts (FUN_00645120, line 0xdad), which 1.14d's
// tables never reach: stubs.md.
std::optional<TomeChange> tome_zero(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item) {
    const int skill = tome_skill(tables, item);
    if (skill < 0 || !counts.has(skill)) return std::nullopt;
    counts.set(skill, 0);
    return TomeChange{ skill, 0 };
}

// FUN_0055e0d0 (the tome's charge, FUN_0055e170 0x55e3ab) and FUN_0055e170's
// scroll branch (0x55e3e9): the entry (fatal 0xfc4 with none in the
// first; the second does nothing) one down; below 1 it's 0, and a right
// hand on it (FUN_006201d0) goes to Attack. The count is sent.
std::optional<TomeChange> tome_used(TomeCounts& counts, int skill) {
    if (skill < 0 || !counts.has(skill)) return std::nullopt;
    int count = counts.count(skill) - 1;
    const bool emptied = count < 1;
    if (emptied) count = 0;
    counts.set(skill, count);
    return TomeChange{ skill, count, false, emptied };
}

// FUN_00579510 0x5798f0: a book (0x12) takes its quantity off, 0 allowed, any scroll 1 (its stack isn't asked).
std::optional<TomeChange> tome_sold(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item) {
    const int skill = tome_skill(tables, item);
    if (skill < 0 || !counts.has(skill)) return std::nullopt;
    const int count = std::max(counts.count(skill) - (of_type(tables, item, "book") ? quantity_stat(item) : 1), 0);
    counts.set(skill, count);
    return TomeChange{ skill, count, false, count == 0 };
}

// FUN_0055fa40 (ECX game, EDX player): over the inventory's list
// (FUN_0063b2c0, the next saved before each): each item stored (mode 0,
// any page) has its skill's count zeroed (FUN_0055f9c0); those on page 0
// are counted. With any counted, a second pass adds each stored page-0
// item (FUN_0055c110 with 1) in list order. A belt's scroll (mode 2)
// zeroes nothing and isn't added again.
std::vector<TomeChange> tome_rebuild(const Tables& tables, TomeCounts& counts, const std::vector<d2d::d2s::Item>& items) {
    std::vector<TomeChange> sent;
    const auto stored = [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kStored; };
    for (const auto& item : items)
        if (stored(item))
            if (auto change = tome_zero(tables, counts, item)) sent.push_back(*change);
    for (const auto& item : items)
        if (stored(item) && page_of(item) == 0)
            if (auto change = tome_update(tables, counts, item, true)) sent.push_back(*change);
    return sent;
}

// FUN_00531040, a saved item by its mode: stored ones go in through
// FUN_00560200, which adds (FUN_0055c270) unless the page is 4 (the stash,
// 0x56039b); the belt's through FUN_0055e9b0 and the worn through
// FUN_005606b0, both adding; the cursor's (mode 4, FUN_0055fb10) adds
// nothing. The entries are there before any item: FUN_00647ee0 gives
// every class CharStats Skill 1..10 at level 1, the scroll and book
// skills among them (throw.md), so an empty tome's skill is at 0.
TomeCounts tome_load(const Tables& tables, const std::vector<d2d::d2s::Item>& items) {
    TomeCounts counts;
    for (const auto& [scroll_skill, book_skill] : tables.book_skills)
        for (const int skill : { scroll_skill, book_skill })
            if (skill >= 0 && !counts.has(skill)) counts.set(skill, 0);
    for (const auto& item : items) {
        if (item.location == d2d::d2s::item_location::kCursor) continue;
        if (item.location == d2d::d2s::item_location::kStored && page_of(item) == kStashPage) continue;
        static_cast<void>(tome_update(tables, counts, item, true));   // the load's 0x22s reach no client yet
    }
    return counts;
}

namespace {

// Item data +0x38 (three magic prefix slots, FUN_00627ec0), +0x3e (three
// suffix slots, FUN_00627f80) and +0x44 (the automagic affix,
// FUN_00627f20), as d2d's item keeps them: a magic item's prefix and
// suffix in slot 0, a rare's or crafted's six affixes in turn, a scroll's
// or tome's Books row in suffix slot 0, the automagic class affix.
std::array<std::uint16_t, 7> affix_words(const d2d::d2s::Item& item) {
    std::array<std::uint16_t, 7> words{};
    constexpr int kMagic = 4, kRare = 6, kCrafted = 8;
    if (item.quality == kMagic) {
        words[0] = std::uint16_t(item.prefix);
        words[3] = std::uint16_t(item.suffix);
    }
    if (item.quality == kRare || item.quality == kCrafted)
        for (std::size_t slot = 0; slot < 3; ++slot) {
            words[slot] = std::uint16_t(item.affixes[slot * 2]);
            words[3 + slot] = std::uint16_t(item.affixes[slot * 2 + 1]);
        }
    if (item.tome >= 0) words[3] = std::uint16_t(item.tome);
    if (item.class_affix > 0) words[6] = std::uint16_t(item.class_affix);
    return words;
}

}  // namespace

// FUN_0055f5d0 (stack item, EDI item): prefix slot i, then suffix slot i,
// for i 0..2, then the automagic affix, each by its low 16 bits; the
// first that differs answers false.
bool same_affixes(const d2d::d2s::Item& one, const d2d::d2s::Item& other) { return affix_words(one) == affix_words(other); }

}  // namespace d2d::rules
