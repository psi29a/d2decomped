// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A revived monster's update is the level monsters' (FUN_005c55c0 swaps no AI): what its think makes goes into the
// level as a plain monster of its own MonStats Align (FUN_005b2a00 -> FUN_005543b0), not on its maker's side: a
// revived Sand Maggot's egg (its MonStats spawn, MagottLay FUN_005cb3c0) is evil. Its end is killself's event 7
// (FUN_005a3aa0): in state 0x36 (a nest being laid) it comes again 3 frames on. Needs the game data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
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
    auto made = new_character(data, 2, "Gravedigger", false, true, rng);
    character.name = "Gravedigger";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    {   // every room up, each with a seed: a unit made in play takes a spot in one (spawn_spot)
        auto& rooms = world->fight.spawning.levels[&open];
        rooms.rooms_up.assign(open.rooms.size(), true);
        rooms.room_seeds.clear();
        for (std::size_t room = 0; room < open.rooms.size(); ++room) rooms.room_seeds.push_back(d2d::rules::Rng{ std::uint32_t(room + 1) });
    }
    const int revive_id = data.skills.by_name.at("Revive");
    const auto& revive_row = *data.skills.get(revive_id);
    world->fight.skill_level = [&](int skill) { return skill == revive_id ? 1 : 0; };
    world->fight.skill_base = world->fight.skill_level;
    auto* actor = world->actor;
    auto& fight = world->fight;
    const int layer = data.monsters.row("sandmaggot1"), zombie = data.monsters.row("zombie1"), young = data.monsters.row("maggotegg1");
    fight.monsters.clear();
    actor->pets.clear();
    auto& corpse = fight.monsters.emplace_back();
    corpse.type = layer;
    fight.summon_one(revive_row, layer, 1, fight.calc_env(), actor->player.x + 1.f, actor->player.y, 100000, 0);
    fight.monsters.clear();
    // An evil zombie in its sight, frozen so only the maggot acts.
    {
        auto& foe = fight.monsters.emplace_back();
        foe.type = zombie; foe.id = 900; foe.stats.hit_points = foe.hit_points = 100000; foe.mode = "NU"; foe.aware = true;
        foe.unit.x = actor->pets.back().monster.unit.x + 3.f; foe.unit.y = actor->pets.back().monster.unit.y;
        foe.frozen_until = 0xffffffffu;
    }
    const Crowd crowd;
    std::uint32_t now = 100000;
    for (int frame = 0; frame < 3000 && fight.monsters.size() == 1; ++frame, now += 40) fight.pets_turn(now, 0.04f, crowd);
    std::printf("level monsters %zu\n", fight.monsters.size());
    assert(fight.monsters.size() > 1);
    const auto& laid = fight.monsters.back();
    std::printf("laid: type %d (maggotegg1 %d), align %d, no_exp %d\n", laid.type, young, laid.align, int(laid.no_exp));
    assert(laid.type == young && laid.align == 0 && laid.no_exp && laid.id > 0);
    assert(actor->pets.size() == 1);                                     // the egg isn't the owner's pet

    // Its end under state 0x36 (d2d's uninterruptable: a nest being laid): event 7 again 3 frames on, then into death.
    auto& pet = actor->pets.back();
    pet.until = now;
    pet.monster.nesting = true;
    fight.pets_turn(now, 0.04f, crowd);
    assert(pet.monster.alive() && pet.until == now + 3 * 40);
    pet.monster.nesting = false;
    now += 3 * 40;
    fight.pets_turn(now, 0.04f, crowd);
    assert(!pet.monster.alive() && pet.monster.mode == "DT");
    std::puts("OK: a revived maggot's egg is the level's, its end waits out state 0x36 (FUN_005c55c0, FUN_005a3aa0)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_revive_update: %s\n", error.what());
    return 1;
}
