// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The item commands d2d refuses where game.exe's PlrMsg.cpp handlers do
// (tools/emu/item_packet_gates.py), through the real World: the item in hand
// by its own id (FUN_005490e0), an empty hand to take (FUN_0054acd0), the
// body slots 1..10 (FUN_0054ad90), a socket's target stored or worn
// (FUN_005491b0), a book in a grid (FUN_00549150). Needs the data; SKIPs
// without it.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;
namespace location = d2d::d2s::item_location;

namespace {

// An item of `code` at (where, slot), id `id`.
d2d::d2s::Item item_at(std::string code, int id, int where, int slot = 0) {
    d2d::d2s::Item item;
    item.code = std::move(code);
    item.id = id;
    item.location = where;
    item.slot = slot;
    item.identified = true;
    if (where == location::kStored) item.panel = d2d::d2s::item_panel::kInventory;
    return item;
}

// Each item's id, place and count, and the hand's id: what a refused command must leave.
std::vector<int> snapshot(const World::Player& player) {
    std::vector<int> out{ player.held ? player.held->id : -1, player.held ? player.held->quantity : 0 };
    for (const auto& item : player.character.items) {
        out.insert(out.end(), { item.id, item.location, item.slot, item.quantity, int(item.socketed_items.size()) });
    }
    return out;
}

}  // namespace

// Each command must leave the items and the hand as they were.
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
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto* actor = world.actor;
    auto& items = actor->character.items;
    constexpr std::uint32_t now = 1000 * kTickMs;

    items.push_back(item_at("hp1", 101, location::kStored));
    items.push_back(item_at("hp1", 102, location::kBelt));
    auto book = item_at("tbk", 103, location::kBelt);
    book.column = 1;
    items.push_back(std::move(book));
    auto belted = item_at("cap", 104, location::kBelt);    // a socketable where no packet fills it
    belted.socketed = true;
    belted.sockets = 1;
    belted.column = 2;
    items.push_back(std::move(belted));
    const auto refused = [&](const Command& command) {
        const auto before = snapshot(*actor);
        world.apply(command, now);
        return snapshot(*actor) == before;
    };

    // Nothing in hand (FUN_005490e0): nothing to drop, wear, stack, socket, box or put in the Cube.
    assert(refused(cmd::Drop{ 101 }));
    assert(refused(cmd::ToBody{ d2d::d2s::body_location::kHead }));
    assert(refused(cmd::Stack{ 101 }));
    assert(refused(cmd::Socket{ 104 }));
    assert(refused(cmd::ScrollToBook{ 103 }));
    assert(refused(cmd::ToBelt{ 3 }));
    assert(refused(cmd::ToCursor{ 999 }));                  // no such item (FUN_00549150)

    actor->held = item_at("tsc", 200, location::kStored);
    // A full hand takes nothing (FUN_0054acd0 sends FUN_00549a60's message).
    assert(refused(cmd::ToCursor{ 101 }));
    // Not the hand's id (FUN_005490e0).
    assert(refused(cmd::Drop{ 201 }));
    // Body slots 1..10 (FUN_0054ad90).
    assert(refused(cmd::ToBody{ 0 }));
    assert(refused(cmd::ToBody{ d2d::d2s::body_location::kRightArmSwitch }));
    assert(refused(cmd::ToBody{ 255 }));
    // A book is taken from a grid only (FUN_00549150: mode 0), not the belt.
    assert(refused(cmd::ScrollToBook{ 103 }));
    // Onto the item in hand itself (FUN_0054b300): its id is in no list.
    assert(refused(cmd::Stack{ 200 }));
    // A socket's target is stored or worn (FUN_005491b0), not in the belt.
    actor->held = item_at("gcv", 202, location::kStored);
    assert(refused(cmd::Socket{ 104 }));
    std::puts("OK: the refusals of PlrMsg.cpp's item packets");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_packet_gates: %s\n", error.what());
    return 1;
}
