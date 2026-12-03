// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Through the real World: a pick-up asked with the inventory open lands in
// the hand (C->S 0x16's third word, FUN_00548b00 case 4 -> FUN_0055cf50),
// not the belt; a full hand leaves the next one lying. The held item into a
// stored Horadric Cube (0x2a, FUN_005628c0) and a stack onto a stored one
// (0x21, FUN_0055e7c0). Needs the data; SKIPs without it.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && !data->town.walk.empty());

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto* actor = world.actor;
    auto& items = actor->character.items;
    std::uint32_t now = 1000 * kTickMs;
    const auto settle = [&] {
        for (int tick = 0; tick < 200 && actor->pick_item >= 0; ++tick) {
            world.tick({}, now + kTickMs, now);
            now += kTickMs;
        }
    };

    // A potion at the feet, asked for with the inventory open: into the hand, not the belt.
    const auto belt_before = std::ranges::count(items, d2d::d2s::item_location::kBelt, &d2d::d2s::Item::location);
    const bool first_lies = world.loot.put({ .code = "hp1" }, actor->player.x, actor->player.y, 1, world.fight.spawning.game, now);
    assert(first_lies);
    const int potion = world.loot.ground.back().id;
    world.apply(cmd::Pickup{ potion, true }, now);
    assert(actor->pick_to_cursor);
    settle();
    assert(world.loot.index_of(potion) < 0);
    assert(actor->held && actor->held->id == potion && actor->held->code == "hp1");
    assert(std::ranges::count(items, d2d::d2s::item_location::kBelt, &d2d::d2s::Item::location) == belt_before);
    // A second one while the hand holds the first: it stays lying (FUN_0063c1e0).
    const bool second_lies = world.loot.put({ .code = "hp1" }, actor->player.x, actor->player.y, 1, world.fight.spawning.game, now);
    assert(second_lies);
    const int second = world.loot.ground.back().id;
    world.apply(cmd::Pickup{ second, true }, now);
    settle();
    assert(world.loot.index_of(second) >= 0 && actor->held->id == potion);

    // A cube in the bag's empty bottom-right corner: the held potion goes into its grid.
    const auto& layout = data->inv_layout[std::size_t(kSorceress)];
    d2d::d2s::Item cube;
    cube.code = "box";
    cube.id = world.loot.next_id++;
    cube.location = d2d::d2s::item_location::kStored;
    cube.panel = d2d::d2s::item_panel::kInventory;
    cube.column = layout.cols - 2;
    cube.row = layout.rows - 2;
    items.push_back(cube);
    world.apply(cmd::ToCube{ cube.id }, now);
    assert(!actor->held);
    const auto in_cube = std::ranges::find(items, potion, &d2d::d2s::Item::id);
    assert(in_cube != items.end() && in_cube->location == d2d::d2s::item_location::kStored && in_cube->panel == d2d::d2s::item_panel::kCube);
    // Not into something that isn't a cube: the stack stays held.
    world.apply(cmd::Pickup{ second, false }, now);   // the second potion, into the bags this time
    settle();
    world.apply(cmd::ToCursor{ potion }, now);
    assert(actor->held && actor->held->id == potion);
    world.apply(cmd::ToCube{ second }, now);
    assert(actor->held && actor->held->id == potion);

    // Keys onto a stored stack of keys: they join it (FUN_0055e590's stack_onto).
    world.apply(cmd::ToCube{ cube.id }, now);         // the potion back in the cube, the hand free
    assert(!actor->held);
    d2d::d2s::Item stored_keys;
    stored_keys.code = "key";
    stored_keys.id = world.loot.next_id++;
    stored_keys.location = d2d::d2s::item_location::kStored;
    stored_keys.panel = d2d::d2s::item_panel::kInventory;
    stored_keys.column = layout.cols - 3;
    stored_keys.row = layout.rows - 1;
    stored_keys.quantity = 5;
    items.push_back(stored_keys);
    d2d::d2s::Item held_keys = stored_keys;
    held_keys.id = world.loot.next_id++;
    held_keys.quantity = 3;
    actor->held = std::move(held_keys);
    world.apply(cmd::Stack{ stored_keys.id }, now);
    assert(!actor->held);
    const auto joined = std::ranges::find(items, stored_keys.id, &d2d::d2s::Item::id);
    assert(joined != items.end() && joined->quantity == 8);
    std::printf("ok: pick-up to the hand, into the cube, onto a stack\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_held_drop_world: %s\n", error.what());
    return 1;
}
