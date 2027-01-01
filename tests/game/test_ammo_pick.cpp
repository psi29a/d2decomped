// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Which hand's ammunition a shot has and spends (Fight::ammo_index), and whether Attack starts, against
// game.exe's own run of FUN_004c5f30, FUN_004c54f0, FUN_0056c4e0 and FUN_0056c3f0, tools/emu/ammo_pick.py:
// every loadout with one weapon at most, on typed-in item rows.

#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <item_price.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <string>

namespace {

struct Case { int right, left, right_count, left_count, starts, client_has, server_has, slot; };

#include "../ammo_pick_cases.inc"

// ammo_pick.py's kinds, in its order: an item code, its ItemTypes row and whether it stacks and is thrown.
struct Kind { const char* code; const char* type; bool stacks, thrown; };
constexpr Kind kKinds[] = {
    { "", "", false, false }, { "sbw", "bow", false, false }, { "lxb", "xbow", false, false },
    { "aqv", "bowq", true, false }, { "cqv", "xboq", true, false }, { "tkf", "tkni", true, true },
    { "opl", "tpot", true, true }, { "ssd", "swor", false, false }, { "buc", "shie", false, false },
};

/// The kinds' ItemTypes, item and base rows, typed in.
void rows(d2d::game::GameData& data) {
    auto& rules = data.rules;
    for (const char* type : { "bow", "xbow", "tkni", "tpot", "swor" }) rules.types[type].equiv = { "weap", "" };
    for (const char* type : { "bowq", "xboq" }) rules.types[type].equiv = { "misl", "" };
    for (const char* type : { "weap", "misl", "shie" }) rules.types[type];
    for (const auto& kind : kKinds) {
        if (!*kind.code) continue;
        rules.item_info[kind.code].type = kind.type;
        rules.item_info[kind.code].kind = std::string(kind.type) == "shie" || std::string(kind.type).ends_with('q') ? 1 : 2;
        rules.item_base[kind.code].stackable = kind.stacks;
        rules.item_base[kind.code].max_stack = kind.stacks ? 100 : 0;
        if (kind.thrown) data.thrown[kind.code] = "throwknife";
    }
}

}  // namespace

/// Every loadout of the .inc against ammo_index and potion_wielded.
int main() try {
    d2d::test::TestData test;
    rows(test.data);
    d2d::game::World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& items = world.actor->character.items;
    int count = 0;
    for (const auto& want : kCases) {
        items.clear();
        bool bow = false;
        for (const auto& [kind, quantity, slot] : { std::array{ want.right, want.right_count, d2d::d2s::body_location::kRightArm },
                                                    std::array{ want.left, want.left_count, d2d::d2s::body_location::kLeftArm } }) {
            if (kind == 0) continue;
            const auto& row = kKinds[std::size_t(kind)];
            auto& item = items.emplace_back();
            item.code = row.code;
            item.location = d2d::d2s::item_location::kEquipped;
            item.slot = slot;
            item.quantity = quantity;
            item.wielded = d2d::rules::type_is(test.data.rules, row.type, "weap");
            bow = bow || kind == 1 || kind == 2;
        }
        const int index = fight.ammo_index();
        const int slot = index >= 0 ? items[std::size_t(index)].slot : 0;
        // A bow's Attack starts on its ammunition, any other on not being a throwing potion (World's two gates).
        const bool starts = bow ? index >= 0 : !fight.potion_wielded();
        // ammo_index answers the server's check (the client's too with a bow; unarmed it says yes and nothing
        // shoots), and names the stack the spend takes when that has some left.
        const bool has = index >= 0;
        const bool same = starts == (want.starts != 0) && has == (want.server_has != 0) && (!bow || has == (want.client_has != 0))
            && (!has || slot == want.slot);
        if (!same) {
            std::fprintf(stderr, "test_ammo_pick: %d/%d x %d/%d: d2d starts %d slot %d, game.exe %d, has %d %d, slot %d\n", want.right,
                         want.left, want.right_count, want.left_count, int(starts), slot, want.starts, want.client_has, want.server_has, want.slot);
            return EXIT_FAILURE;
        }
        ++count;
    }
    std::printf("ammo pick: %d loadouts match game.exe\n", count);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ammo_pick: %s\n", error.what());
    return 1;
}
