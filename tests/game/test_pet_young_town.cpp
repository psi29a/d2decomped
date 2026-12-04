// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A pet's young made in a town stay there: FUN_005b2a00 (a think's make) has no town test, so what a pet's
// think makes in the camp goes into the camp's own monster list (Fight::enter keeps one for a town as for any
// level), thinks there, and is there again after leaving and coming back. Needs the game data; SKIPs without it.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, 2, "Gravedigger", false, true, rng);
    character.name = "Gravedigger";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    const auto& town = data.town;
    auto& fight = world->fight;
    assert(world->level == &town && fight.mon_level == &town && fight.monsters.empty());   // the camp's own list, empty
    // A young one made there (what a pet's think hands back: Fight::pets_turn adds `born` in a town too).
    const int zombie = data.monsters.row("zombie1");
    Monster young;
    young.type = zombie; young.stats.hit_points = young.hit_points = 100; young.mode = "NU";
    young.unit.x = world->actor->player.x + 4.f; young.unit.y = world->actor->player.y;
    const int added = fight.add_monster(std::move(young));
    assert(added == 0 && fight.monsters.size() == 1);
    const int young_id = fight.monsters[0].id;
    // The World runs the camp's monsters when it has any (World::tick_level: monsters_about): its think comes due.
    std::uint32_t now = 40;
    for (int frame = 0; frame < 50; ++frame, now += 40) world->tick({}, now, now - 40);
    assert(fight.monsters.size() == 1 && fight.monsters[0].next_act != 0);
    // Out to the Blood Moor and back: the camp's list is kept as it was, the young in it.
    const auto* moor = data.level(d2d::rules::level_ids::kBloodMoor);
    fight.enter(moor);
    assert(fight.mon_level == moor && fight.monster_index(young_id) < 0);
    fight.enter(&town);
    assert(fight.mon_level == &town && fight.monster_index(young_id) >= 0);
    std::puts("OK: a young one made in the camp stays in the camp's own list and thinks there (FUN_005b2a00: no town test)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_young_town: %s\n", error.what());
    return 1;
}
