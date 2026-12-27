// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A finishing hit releases the charges by their states' ids, not in the order
// they were gained (FUN_005d5220, the list at the data tables' +0x16c). Needs
// the game data.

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
    // Claws of Thunder first (its second release is a nova of 64), then Blades of Ice (its third scatters
    // missiles): game.exe releases by state id, Blades of Ice's (126) before Claws of Thunder's (127).
    const auto& claws = *data->skills.get(data->skills.by_name.at("Claws of Thunder"));
    const auto& blades = *data->skills.get(data->skills.by_name.at("Blades of Ice"));
    world.fight.skill_level = [](int) { return 1; };
    world.fight.charge(claws, 0);
    world.fight.charge(claws, 0);
    for (int k = 0; k < 3; ++k) world.fight.charge(blades, 0);
    const auto before = world.fight.missiles.size();
    d2d::rules::Rng seed{ 5 };
    std::vector<Fight::Charge> held = world.actor->charges;
    world.fight.release(held, float(world.actor->player.x), float(world.actor->player.y), 1000, false, seed);
    const auto& missiles = world.fight.missiles;
    assert(held.empty() && missiles.size() > before + 64);
    assert(missiles[before].skill == blades.id && missiles.back().skill == claws.id);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_release_order: %s\n", error.what());
    return 1;
}
