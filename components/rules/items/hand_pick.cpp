// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of hand_pick.hpp's functions; their notes are in the header.
#include "hand_pick.hpp"

#include "item_price.hpp"
#include "rules.hpp"
#include "wear.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::rules {

// FUN_00629fe0 looks the item record's +0xc0 (weapons.txt wclass) up in the eight pairs at 0x7446a0
// (combat.md "the weapon in hand"); a missing key answers 0.
int wclass_key(std::string_view wclass) {
    static constexpr std::array<std::pair<std::string_view, int>, 8> kKeys = { {
        { "bow", 1 }, { "1hs", 2 }, { "1ht", 3 }, { "stf", 4 }, { "2hs", 5 }, { "2ht", 6 }, { "xbw", 7 }, { "ht1", 12 } } };
    for (const auto& [name, key] : kKeys)
        if (name == wclass) return key;
    return 0;
}

// The body grid's cells 1..10 (FUN_0063add0 grid 0), each item's type tests (FUN_00629bb0: its type, then its
// type2), FUN_00629fe0's key, FUN_00628660's component, FUN_0062a4e0, and FUN_0063bef0's wielded weapon.
std::vector<WornItem> worn_items(const Tables& tables, const std::vector<d2d::d2s::Item>& items) {
    std::vector<WornItem> worn;
    const auto* wielded = wielded_weapon(tables, items);
    for (std::size_t index = 0; index < items.size(); ++index) {
        const auto& item = items[index];
        if (item.location != d2d::d2s::item_location::kEquipped || item.slot < d2d::d2s::body_location::kFirst
            || item.slot > d2d::d2s::body_location::kLast) continue;
        WornItem row{ .cell = item.slot, .usable = item_usable(item), .wielded = &item == wielded, .index = int(index) };
        const auto* info = info_of(tables, item);
        const auto base = tables.item_base.find(item.code);
        const std::string none;
        const auto& type = info ? info->type : none;
        const auto& type2 = base != tables.item_base.end() ? base->second.type2 : none;
        row.melee = type_is(tables, type, "mele") || type_is(tables, type2, "mele");
        row.weapon = type_is(tables, type, "weap") || type_is(tables, type2, "weap");
        if (base != tables.item_base.end()) {
            row.class_key = wclass_key(base->second.wclass);   // the record's +0xc0 (FUN_00628500), as FUN_0064f060 reads it
            row.component = base->second.component;
        }
        worn.push_back(row);
    }
    std::ranges::sort(worn, {}, &WornItem::cell);
    return worn;
}

// FUN_0063c050 walks cells 0..10: a one-hand swung or thrust weapon or a claw (key 2, 3, 12) is component 5
// when it is the wielded weapon, 6 when it isn't (whichever hand holds it); any other item by its component.
const WornItem* worn_by_component(std::span<const WornItem> worn, int component) {
    for (const auto& row : worn) {
        if (row.class_key == 2 || row.class_key == 3 || row.class_key == 12) {
            if ((component == 6 && !row.wielded) || (component == 5 && row.wielded)) return &row;
        } else if (row.component == component) {
            return &row;
        }
    }
    return nullptr;
}

// FUN_005d92d0 (unit in EAX): FUN_0063c050's 6 and 5 both ItemTypes 0x2e; no usable test (FUN_0062a4e0).
bool two_melee(std::span<const WornItem> worn) {
    const auto* left = worn_by_component(worn, 6);
    const auto* right = worn_by_component(worn, 5);
    return left && left->melee && right && right->melee;
}

// FUN_00535bc0 (ECX unit): the default is FUN_0063c9b0's, cell 4's then cell 5's usable weapon (0x2d). A two-handed
// class (FUN_006235a0) with weapsel 2 takes component 5's item, or component 6's when 5's is none or no weapon, or
// when 6's is a weapon and the node's flags (FUN_006446a0) have 0x2000; that one only when a usable weapon.
const WornItem* weapsel2_pick(std::span<const WornItem> worn, bool two_handed_class, bool left_flag) {
    const WornItem* fallback = nullptr;
    for (const int cell : { d2d::d2s::body_location::kRightArm, d2d::d2s::body_location::kLeftArm }) {
        const auto found = std::ranges::find(worn, cell, &WornItem::cell);
        if (!fallback && found != worn.end() && found->weapon && found->usable) fallback = &*found;
    }
    if (!two_handed_class) return fallback;
    const auto* right = worn_by_component(worn, 5);
    const auto* left = worn_by_component(worn, 6);
    const auto* pick = (!right || !right->weapon || (left && left->weapon && left_flag)) ? left : right;
    return pick && pick->weapon && pick->usable ? pick : fallback;
}

// FUN_0064f060 for a player (type 0; compcode.md "The COF name"), as FUN_0064f380 asks it for the unit's
// composite. The hand it reads is slot 4's item when usable (FUN_0062a4e0) and component 5 or 6, else slot 5's
// when usable; with none, or in mode 0 (DT) or 0x11 (DD), CharStats baseWClass (row +0x4c), "hth" for every
// 1.14d class. Two weapons (ItemTypes 0x2d, both usable): a Barbarian's by the wielded one's class key
// (FUN_0063bef0, else slot 4's) and the other's, 1js / 1jt / 1st / 1ss; an Assassin's ht2. Else the hand's
// 2handedwclass when FUN_0063d340 answers 2, its wclass otherwise (FUN_00628530 / FUN_00628500).
// The appearance composite (compcode::weapon_class, FUN_00504af0) differs: it reads the look bytes, broken
// and flagged items included, and gives two claws ht1.
std::string_view unit_weapon_class(const Tables& tables, const std::vector<d2d::d2s::Item>& items, int player_class, int mode) {
    constexpr std::string_view kBaseClass = "hth";
    constexpr int kModeDeath = 0, kModeDead = 0x11;
    constexpr int kBarbarian = 4, kAssassin = 6;
    const auto in_hand = [&](int slot) -> const d2d::d2s::Item* {
        const auto found = std::ranges::find_if(items, [&](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == slot; });
        return found == items.end() ? nullptr : &*found;
    };
    const auto usable = [](const d2d::d2s::Item* item) { return item && item_usable(*item) ? item : nullptr; };
    const auto base_of = [&](const d2d::d2s::Item* item) -> const ItemBase* {
        const auto found = item ? tables.item_base.find(item->code) : tables.item_base.end();
        return found == tables.item_base.end() ? nullptr : &found->second;
    };
    const auto component = [&](const d2d::d2s::Item* item) { const auto* base = base_of(item); return base ? base->component : 16; };
    const auto weapon = [&](const d2d::d2s::Item* item) {
        const auto* info = item ? info_of(tables, *item) : nullptr;
        const auto* base = base_of(item);
        return (info && type_is(tables, info->type, "weap")) || (base && type_is(tables, base->type2, "weap"));
    };
    const auto key_of = [&](const d2d::d2s::Item* item) {
        const auto* base = base_of(item);
        return base ? wclass_key(base->wclass) : 0;
    };
    const auto* right_held = in_hand(d2d::d2s::body_location::kRightArm);
    const auto* left_held = in_hand(d2d::d2s::body_location::kLeftArm);
    const auto* right = usable(right_held);
    const auto* left = usable(left_held);
    const auto* hand = right && (component(right) == 5 || component(right) == 6) ? right : left;
    if (mode == kModeDeath || mode == kModeDead || !hand || (component(hand) != 5 && component(hand) != 6)) return kBaseClass;
    if (player_class == kBarbarian && weapon(right) && weapon(left)) {
        const auto* wielded = wielded_weapon(tables, items);
        const auto* first = wielded ? wielded : right;
        const auto* second = first == right ? left : right;
        constexpr int kSwing = 2, kThrust = 3;
        const int first_key = key_of(first), second_key = key_of(second);
        if (first_key == kSwing && second_key == kThrust) return "1js";
        if (first_key == kThrust && second_key == kThrust) return "1jt";
        if (first_key == kThrust && second_key == kSwing) return "1st";
        return "1ss";
    }
    if (player_class == kAssassin && weapon(right) && weapon(left)) return "ht2";
    const auto* base = base_of(hand);
    if (!base) return kBaseClass;
    return hands_wield(tables, right_held, left_held, player_class == kBarbarian) == 2 ? std::string_view(base->wclass2) : std::string_view(base->wclass);
}

// FUN_0064f5b0 for a player with its `special` flag set (the unit draw's FUN_0064fa00): mode 0 or 0x11 names
// "hth " without asking the resolver, and mode 0xb keeps the resolver's token only when it is one of the six
// one-hand classes, else "hth " (compcode.md "The COF name").
std::string_view player_cof_class(std::string_view unit_class, int mode) {
    constexpr std::string_view kBaseClass = "hth";
    constexpr int kModeDeath = 0, kModeThrow = 0xb, kModeDead = 0x11;
    if (mode == kModeDeath || mode == kModeDead) return kBaseClass;
    if (mode != kModeThrow) return unit_class;
    for (const std::string_view one_hand : { "1hs", "1ht", "1js", "1jt", "1ss", "1st" })
        if (unit_class == one_hand) return unit_class;
    return kBaseClass;
}

// The in-game hero's COF class: FUN_0064f060's pick for the unit (unit_weapon_class), named by FUN_0064f5b0 (player_cof_class).
std::string_view draw_weapon_class(const Tables& tables, const std::vector<d2d::d2s::Item>& items, int player_class, int mode) {
    return player_cof_class(unit_weapon_class(tables, items, player_class, mode), mode);
}

}  // namespace d2d::rules
