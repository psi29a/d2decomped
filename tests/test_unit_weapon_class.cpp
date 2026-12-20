// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The weapon class a player animates with (FUN_0064f060, rules::unit_weapon_class): hth with nothing usable in
// hand or in the death modes, a two-hander held in both hands its 2handedwclass, a Barbarian's two weapons by the
// wielded one first, an Assassin's two claws ht2 (the look's FUN_00504af0 says ht1). No game data: the bases typed in.

#include <d2s_items.hpp>
#include <hand_pick.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string_view>
#include <vector>

using d2d::d2s::Item;
using d2d::rules::unit_weapon_class;

int main() try {
    d2d::rules::Tables tables;
    tables.types["weap"] = {};
    tables.types["swor"] = { .equiv = { "weap", "" } };
    tables.types["knif"] = { .equiv = { "weap", "" } };
    tables.types["h2h"] = { .equiv = { "weap", "" } };
    tables.types["shie"] = {};
    tables.item_info["ssd"] = { .type = "swor" };                            // a one-hand sword
    tables.item_info["gsd"] = { .type = "swor", .two_handed = true };        // a two-hand sword a Barbarian holds in one
    tables.item_info["gsd"].one_or_two = true;
    tables.item_info["dgr"] = { .type = "knif" };                            // a dagger: a thrust
    tables.item_info["ktr"] = { .type = "h2h" };                             // a claw
    tables.item_info["buc"] = { .type = "shie" };
    tables.item_base["ssd"] = { .wclass = "1hs", .wclass2 = "1hs", .component = 5 };
    tables.item_base["gsd"] = { .wclass = "1hs", .wclass2 = "2hs", .component = 5 };
    tables.item_base["dgr"] = { .wclass = "1ht", .wclass2 = "1ht", .component = 5 };
    tables.item_base["ktr"] = { .wclass = "ht1", .wclass2 = "ht1", .component = 5 };
    tables.item_base["buc"] = { .component = 7 };

    const auto worn = [](const char* code, int slot) {
        Item made;
        made.code = code;
        made.identified = true;
        made.location = d2d::d2s::item_location::kEquipped;
        made.slot = slot;
        return made;
    };
    constexpr int kRight = d2d::d2s::body_location::kRightArm, kLeft = d2d::d2s::body_location::kLeftArm;
    constexpr int kAttack = 7, kDeath = 0, kDead = 0x11;
    constexpr int kSorceress = 1, kBarbarian = 4, kAssassin = 6;

    assert(unit_weapon_class(tables, {}, kSorceress, kAttack) == "hth");
    std::vector<Item> sword = { worn("ssd", kRight), worn("buc", kLeft) };
    assert(unit_weapon_class(tables, sword, kSorceress, kAttack) == "1hs");
    assert(unit_weapon_class(tables, sword, kSorceress, kDeath) == "hth" && unit_weapon_class(tables, sword, kSorceress, kDead) == "hth");
    sword[0].flags |= 0x100;                                                 // broken: no longer usable (FUN_0062a4e0)
    assert(unit_weapon_class(tables, sword, kSorceress, kAttack) == "hth");
    sword[0].flags = 0x4000;                                                 // short of its requirements: the same
    assert(unit_weapon_class(tables, sword, kSorceress, kAttack) == "hth");
    std::printf("OK: hth with no usable weapon, or dying\n");

    const std::vector<Item> great = { worn("gsd", kRight) };
    assert(unit_weapon_class(tables, great, kSorceress, kAttack) == "2hs");
    std::printf("OK: a two-hander held in both hands takes its 2handedwclass\n");

    std::vector<Item> pair = { worn("ssd", kRight), worn("dgr", kLeft) };
    pair[0].wielded = true;
    assert(unit_weapon_class(tables, pair, kBarbarian, kAttack) == "1js");
    pair[0].wielded = false;
    pair[1].wielded = true;
    assert(unit_weapon_class(tables, pair, kBarbarian, kAttack) == "1st");
    std::printf("OK: a Barbarian's pair by the wielded weapon first\n");

    const std::vector<Item> claws = { worn("ktr", kRight), worn("ktr", kLeft) };
    assert(unit_weapon_class(tables, claws, kAssassin, kAttack) == "ht2");
    const std::vector<Item> claw = { worn("ktr", kRight) };
    assert(unit_weapon_class(tables, claw, kAssassin, kAttack) == "ht1");
    std::printf("OK: an Assassin's two claws ht2, one ht1\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_unit_weapon_class: %s\n", error.what());
    return 1;
}
