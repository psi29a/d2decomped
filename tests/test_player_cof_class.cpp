// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules compcode
// The weapon class the in-game hero's COF is named with (rules::draw_weapon_class: FUN_0046e740 -> FUN_0064fa00 ->
// FUN_0064f5b0 -> FUN_0064f060), not the look bytes' (FUN_00504af0, compcode::weapon_class: the char-select preview's):
// a broken weapon draws hth, a throw keeps only a one-hand class, death is hth. No game data: the bases typed in.
// `test_player_cof_class --dump` prints every (token, mode) answer of player_cof_class for tools/emu/player_cof_class.py.

#include <compcode.hpp>
#include <d2s_items.hpp>
#include <hand_pick.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <cstring>
#include <exception>
#include <string_view>
#include <vector>

using d2d::d2s::Item;
using d2d::rules::draw_weapon_class;
using d2d::rules::player_cof_class;

int main(int argc, char** argv) try {
    constexpr int kModeCount = 20, kThrow = 0xb, kAttack = 7, kDeath = 0, kDead = 0x11;
    if (argc > 1 && std::strcmp(argv[1], "--dump") == 0) {
        for (std::size_t id = 1; id < d2d::compcode::kWClass.size(); ++id)
            for (int mode = 0; mode < kModeCount; ++mode)
                std::printf("%s %d %s\n", d2d::compcode::kWClass[id].data(), mode, std::string(player_cof_class(d2d::compcode::kWClass[id], mode)).c_str());
        return 0;
    }
    d2d::rules::Tables tables;
    tables.types["weap"] = {};
    tables.types["swor"] = { .equiv = { "weap", "" } };
    tables.item_info["ssd"] = { .type = "swor" };
    tables.item_base["ssd"] = { .wclass = "1hs", .wclass2 = "1hs", .component = 5 };
    constexpr int kSorceress = 1;
    Item sword;
    sword.code = "ssd";
    sword.identified = true;
    sword.location = d2d::d2s::item_location::kEquipped;
    sword.slot = d2d::d2s::body_location::kRightArm;
    std::vector<Item> items = { sword };

    // The look bytes' class for the same sword (right hand component 1, 1hs = id 4): the preview's.
    std::vector<d2d::compcode::Entry> table(0x100);
    table[1] = { .code = "ssd", .wclass = 4, .wclass2 = 4, .type = 0, .armor = false };
    assert(d2d::compcode::weapon_class(kSorceress, table, 1, 0xff, 0xff) == "1hs");
    assert(draw_weapon_class(tables, items, kSorceress, kAttack) == "1hs");
    items[0].flags |= 0x100;                                                   // broken: FUN_0062a4e0 says unusable
    assert(d2d::compcode::weapon_class(kSorceress, table, 1, 0xff, 0xff) == "1hs");   // the look bytes still read it
    assert(draw_weapon_class(tables, items, kSorceress, kAttack) == "hth");           // the unit's class doesn't
    std::printf("OK: a broken weapon draws hth, the look bytes' class stays 1hs\n");

    assert(player_cof_class("1hs", kDeath) == "hth" && player_cof_class("1hs", kDead) == "hth");
    for (const std::string_view one_hand : { "1hs", "1ht", "1js", "1jt", "1ss", "1st" }) assert(player_cof_class(one_hand, kThrow) == one_hand);
    for (const std::string_view other : { "hth", "2hs", "2ht", "bow", "xbw", "stf", "ht1", "ht2" }) assert(player_cof_class(other, kThrow) == "hth");
    assert(player_cof_class("2hs", kAttack) == "2hs" && player_cof_class("bow", kAttack) == "bow");
    std::printf("OK: death is hth, a throw keeps only a one-hand class\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_player_cof_class: %s\n", error.what());
    return 1;
}
