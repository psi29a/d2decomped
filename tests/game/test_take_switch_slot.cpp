// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// No packet takes a weapon-switch slot's item: C->S 0x1c has slots 1..10
// (FUN_0054aec0), 0x19 a stored item (FUN_00549150), 0x24 a belt item
// (FUN_005492f0) (tools/emu/item_packet_gates.py). So cmd::ToCursor leaves it,
// for the lead, a co-op partner and a joined player. Needs the data; SKIPs
// without it.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;
namespace body = d2d::d2s::body_location;

// Each switch slot, asked for by each of three players, stays worn.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->item_tables);

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    d2d::d2s::Item spare;
    spare.code = "sst";
    spare.id = 900;
    spare.location = d2d::d2s::item_location::kEquipped;
    spare.identified = true;
    for (const int slot : { body::kRightArmSwitch, body::kLeftArmSwitch }) {
        spare.slot = slot;
        character.items = { spare };
        character.panel = panel_stats(*data, character.header, character.items, character.stats);
        World world(&*data, -1, -1);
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
