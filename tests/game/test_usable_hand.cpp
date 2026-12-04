// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The weapon in hand is FUN_0063c9b0's: the right hand's usable one, else the left's. A broken sword in the
// right hand and a sound one in the left arm the player with the left's, so Vengeance's base (FUN_005cfd20 ->
// FUN_00535bc0) reads the armed stats, not the bare 1-2 (gear_active skips the broken one). Needs the game data.

#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng made_rng{ 7 };
    auto made = new_character(*data, 3, "Avenger", false, true, made_rng);   // a paladin
    Character character;
    character.character_class = 3;
    character.name = "Avenger";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    namespace loc = d2d::d2s::item_location;
    namespace body = d2d::d2s::body_location;
    auto& items = world.actor->character.items;
    std::erase_if(items, [](const d2d::d2s::Item& item) { return item.location == loc::kEquipped && (item.slot == body::kRightArm || item.slot == body::kLeftArm); });
    auto& broken = items.emplace_back();
    broken.code = "ssd"; broken.location = loc::kEquipped; broken.slot = body::kRightArm; broken.id = 9201;
    broken.flags = 0x100;                                     // broken: FUN_0062a4e0 refuses it
    auto& sound = items.emplace_back();
    sound.code = "ssd"; sound.location = loc::kEquipped; sound.slot = body::kLeftArm; sound.id = 9202;
    const auto armed = world.fight.player_fighter();
    assert(armed.armed);
    // Both broken: no usable weapon, the bare stats.
    items.back().flags = 0x100;
    const auto bare = world.fight.player_fighter();
    assert(!bare.armed);
    std::printf("usable hand ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_usable_hand: %s\n", error.what());
    return 1;
}
