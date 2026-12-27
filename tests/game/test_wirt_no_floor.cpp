// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Wirt's body with no floor for the leg (FUN_00583e70, FUN_00559a30 answering
// 0): it keeps mode 0 and drops the leg when operated again.

#include <character.hpp>
#include <character_store.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

using namespace d2d::game;

int main() try {
    const char* data_dir = std::getenv("D2_MPQ_DIR");
    if (!data_dir) return D2D_TEST_SKIPPED;
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? std::filesystem::path(patch) : std::filesystem::path{}, 3397892852u);
    assert(data);
    if (!data->patched) return D2D_TEST_SKIPPED;                     // 1.14d's tables: set D2_PATCH_INSTALLER

    d2d::rules::Rng rng(7);
    auto made = new_character(*data, 1, "Headless", false, true, rng);
    Character character;
    character.character_class = 1;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    World world(&*data, -1, -1);
    world.enter(character);

    const auto* tristram = data->level(d2d::rules::level_ids::kTristram);
    assert(tristram);
    populate_level(*data, world.fight.spawning, *tristram);
    const auto corpse = std::ranges::find(tristram->npcs, d2d::rules::operate_fn::kWirtBody, &Npc::operate_fn);
    assert(corpse != tristram->npcs.end());
    const int index = int(corpse - tristram->npcs.begin());
    world.arrive(tristram, corpse->x + 3, corpse->y, "test");
    const auto legs = [&] { return std::ranges::count_if(world.loot.ground, [](const auto& item) { return item.item.code == "leg"; }); };

    auto& body = const_cast<Npc&>(*corpse);
    const float body_x = body.x, body_y = body.y;
    body.x = body.y = -4000.f;                                        // off every room: no floor (FUN_00555da0)
    world.operate(index, 1000);
    body.x = body_x; body.y = body_y;
    assert(legs() == 0 && world.wirt_gold.empty());
    world.operate(index, 2000);
    assert(legs() == 1 && world.wirt_gold.size() == 1);                // the old port had used the body up
    std::puts("OK: Wirt's body keeps its leg until there's a floor for it");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_wirt_no_floor: %s\n", error.what());
    return 1;
}
