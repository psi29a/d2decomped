// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// No packet takes a weapon-switch slot's item: C->S 0x1c has slots 1..10
// (FUN_0054aec0), 0x19 a stored item (FUN_00549150), 0x24 a belt item
// (FUN_005492f0) (tools/emu/item_packet_gates.py). So cmd::ToCursor leaves it,
// for the lead, a co-op partner and a joined player. Made-up rows
// (test_data.hpp): no game data.

#include <character.hpp>
#include <d2s_items.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/order.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;
namespace body = d2d::d2s::body_location;

// Each switch slot, asked for by each of three players, stays worn.
int main() try {
    d2d::test::TestData test;
    test.data.rules.item_info["sst"] = { .type = "staf", .kind = 2 };
    test.data.rules.types["staf"] = {};
    Character character;
    character.character_class = 1;
    character.name = "Headless";
    d2d::d2s::Item spare;
    spare.code = "sst";
    spare.id = 900;
    spare.location = d2d::d2s::item_location::kEquipped;
    spare.identified = true;
    for (const int slot : { body::kRightArmSwitch, body::kLeftArmSwitch }) {
        spare.slot = slot;
        character.items = { spare };
        World world(&test.data, -1, -1);
        world.enter(character);
        const int lead = world.actor->id;
        const int partner = world.join(character, false).id;    // one screen
        const int joiner = world.join(character, true).id;      // a LAN joiner
        std::uint32_t now = 1000 * kTickMs;
        for (const int id : { lead, partner, joiner }) {
            auto* player = world.player_by_id(id);
            assert(player);
            // The id the game gave it as the character came in.
            const auto worn = std::ranges::find(player->character.items, slot, &d2d::d2s::Item::slot);
            assert(worn != player->character.items.end());
            const Order order{ id, cmd::ToCursor{ worn->id } };
            world.tick({ &order, 1 }, now + kTickMs, now);
            now += kTickMs;
            assert(!player->held);
            assert(std::ranges::count(player->character.items, slot, &d2d::d2s::Item::slot) == 1);
        }
    }
    std::puts("OK: a weapon-switch slot's item stays where it is");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_take_switch_slot: %s\n", error.what());
    return 1;
}
