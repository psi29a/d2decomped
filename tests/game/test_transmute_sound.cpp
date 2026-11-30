// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Transmute's sound: anything made ends in the player's unit event 4 (FUN_00553380 at 0x566439), which the
// client's class voice (FUN_004cb9c0, table 0x4cbd7c) plays as sound 0xb, cursor_convert_item; a recipe found
// plays nothing first (no server call sends event 3, cursor_convert_ready), and a Cube that answers no recipe
// plays nothing. Needs the 1.14d game data; SKIPs without it.

#include <character.hpp>
#include <character_store.hpp>
#include <cues.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <sound_ids.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>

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
    auto made = new_character(data, d2d::d2s::kSorceress, "Cubist", false, true, rng);
    character.name = "Cubist";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    auto& items = world->actor->character.items;
    std::erase_if(items, [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kCube; });
    const auto count = [&](int sound) { return std::ranges::count(world->cues.due, sound, &Cues::Cue::sound); };
    const auto into_cube = [&](const char* code, int column) {
        auto& gem = items.emplace_back();
        gem.code = code; gem.location = d2d::d2s::item_location::kStored; gem.panel = d2d::d2s::item_panel::kCube;
        gem.column = column; gem.row = 0; gem.id = 7000 + column; gem.simple = true;
    };
    // One chipped ruby: no recipe, no sound.
    into_cube("gcr", 0);
    world->cues.due.clear();
    world->apply(cmd::Transmute{}, 1000);
    assert(count(d2d::rules::sound_ids::kCursorConvertReady) == 0 && count(d2d::rules::sound_ids::kCursorConvertItem) == 0);
    // Three: a flawed ruby, and sound 0xb alone.
    into_cube("gcr", 1);
    into_cube("gcr", 2);
    world->cues.due.clear();
    world->apply(cmd::Transmute{}, 2000);
    const bool flawed = std::ranges::any_of(items, [](const d2d::d2s::Item& item) { return item.code == "gfr" && item.panel == d2d::d2s::item_panel::kCube; });
    std::printf("flawed ruby %d; convert_ready %td, convert_item %td\n", int(flawed), count(d2d::rules::sound_ids::kCursorConvertReady),
                count(d2d::rules::sound_ids::kCursorConvertItem));
    assert(flawed);
    assert(count(d2d::rules::sound_ids::kCursorConvertReady) == 0 && count(d2d::rules::sound_ids::kCursorConvertItem) == 1);
    std::puts("OK: a transmute that makes something plays cursor_convert_item alone (event 4, FUN_004cb9c0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_transmute_sound: %s\n", error.what());
    return 1;
}
