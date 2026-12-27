// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Releases 37 and 143 step the caster's seed once before anything (FUN_005d4e70,
// FUN_005d4f40), even with no missile for the count: Fists of Fire's first
// charge. tools/emu/release_ring.py runs game.exe's. Needs the game data.

#include <character.hpp>
#include <character_store.hpp>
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
#include <vector>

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
    auto made_character = new_character(*data, 6, "Headless", false, true, made_rng);
    Character character;
    character.character_class = 6;
    character.name = "Headless";
    character.header = made_character.header;
    character.stats = made_character.stats;
    character.items = made_character.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    world.fight.skill_level = [](int) { return 1; };
    const auto& fists = *data->skills.get(data->skills.by_name.at("Fists of Fire"));
    world.fight.charge(fists, 0);
    std::vector<Fight::Charge> held = world.actor->charges;
    d2d::rules::Rng seed{ 5 }, stepped{ 5 };
    static_cast<void>(stepped.next());
    world.fight.release(held, float(world.actor->player.x), float(world.actor->player.y), 1000, false, seed);
    assert(world.fight.missiles.empty() && world.fight.pending.empty());   // no missile for the first charge
    assert(seed.low == stepped.low && seed.high == stepped.high);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_release_ring_seed: %s\n", error.what());
    return 1;
}
