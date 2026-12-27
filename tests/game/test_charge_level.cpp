// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A charge-up's state keeps the level of its first charge: FUN_005d3320 writes
// stat 0x15f only when it makes the list. tools/emu/charge_add.py runs
// game.exe's. The hit that adds it is a plain one at the skill's to-hit with
// the weapon's whole share (FUN_005d3490, tools/emu/charge_hit.py). Needs the
// game data.

#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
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
    // The six charge-ups' own hit: no ED, no flat damage, the weapon's whole share, not a kick.
    for (const auto* name : { "Tiger Strike", "Fists of Fire", "Cobra Strike", "Claws of Thunder", "Blades of Ice", "Royal Strike" }) {
        const auto& skill = *data->skills.get(data->skills.by_name.at(name));
        const auto swing = world.fight.skill_swing(skill, 25, world.fight.calc_env(), true);
        assert(swing.ed_pct == 0 && swing.flat == 0 && swing.srcdam == 128 && !swing.kick && swing.skill_hi == 0 && swing.conv_type < 0);
    }
    int level = 20;
    world.fight.skill_level = [&level](int) { return level; };
    const auto& fists = *data->skills.get(data->skills.by_name.at("Fists of Fire"));
    world.fight.charge(fists, 0);
    level = 25;                                                      // more +skills gear for the second charge
    world.fight.charge(fists, 40);
    assert(world.actor->charges.size() == 1);
    assert(world.actor->charges.front().count == 2 && world.actor->charges.front().level == 20);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_level: %s\n", error.what());
    return 1;
}
