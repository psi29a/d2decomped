// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A save's transient item flags are gone once it joins: FUN_00539760 runs FUN_00597b00 (0x539a0b), whose
// FUN_005979b0 clears the 8 of the table at 0x738c4c. docs/research/re/items.md "Identifying an item". No game data.
#include <character.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <utility>

// A loaded item and its filler lose the flags FUN_005979b0 clears and keep the rest.
int main() try {
    using namespace d2d::game;
    GameData game_data;
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(20, 20, 0, 1);
    field.walk.resize(100 * 100);
    World world(&game_data, -1, -1);
    world.level = &field;
    world.fight.enter(&field);
    Character entering;
    entering.expansion = true;
    d2d::d2s::Item item{ .code = "cap" };
    item.location = d2d::d2s::item_location::kStored;
    item.flags = 0x402eb | 0x810;                          // every transient flag, identified and socketed
    item.socketed_items.emplace_back().flags = 0x1 | 0x10;
    entering.items.push_back(std::move(item));
    world.take_character(entering);
    const auto& loaded = world.actor->character.items.at(0);
    assert(loaded.flags == 0x810);
    assert(loaded.socketed_items.at(0).flags == 0x10);
    std::puts("OK: transient item flags cleared at the join");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_transient_item_flags: %s\n", error.what());
    return 1;
}
