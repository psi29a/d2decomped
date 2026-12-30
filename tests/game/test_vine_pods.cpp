// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The druid's vines' trail through the loaded data (States.txt vine_beast's cltactivefunc 89, FUN_004f0f30): Skills.txt row
// 294's cltmissiled and cltmissilec and the row after it are loaded, so a walking or standing vine leaves its pods. Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <set>
#include <string>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

// A vine walking and then standing lays each of FUN_004f0f30's rows.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    const auto* attack = data->skills.get(294);
    assert(attack && attack->clt_missile_d == "vine beast neutral" && attack->clt_missile_abc[2] == "vine beast walk 1");

    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kDruid, "Headless", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kDruid;
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    auto& fight = world.fight;
    fight.monsters.clear();

    // A Poison Creeper (Plague Poppy, aurastate vine_beast) as the player's pet, moved on by hand.
    const int poppy = data->skills.by_name.at("Plague Poppy");
    auto& pet = fight.actor->pets.emplace_back();
    pet.skill = poppy;
    pet.where = &open;
    pet.monster.type = data->monsters.row("plaguepoppy");
    pet.monster.hit_points = pet.monster.stats.hit_points = 100;
    pet.monster.unit.x = fight.actor->player.x;
    pet.monster.unit.y = fight.actor->player.y;

    std::set<std::string> pods;
    for (int frame = 0; frame < 400; ++frame) {
        pet.monster.mode = frame < 200 ? "WL" : "NU";
        pet.monster.unit.x = fight.actor->player.x + float(frame % 40);
        now += kTickMs;
        fight.pending.clear();
        fight.sanctuary_gleams(now);
        for (const auto& missile : fight.pending)
            if (missile.info && missile.info->name.starts_with("vine beast")) { assert(missile.visual_only); pods.insert(missile.info->name); }
    }
    for (const char* row : { "vine beast walk 1", "vine beast walk 2", "vine beast neutral", "vine beast neutral fade" }) assert(pods.contains(row));
    std::printf("test_vine_pods: %zu rows laid\n", pods.size());
    return 0;
} catch (const std::exception& error) {
    std::printf("test_vine_pods: %s\n", error.what());
    return 1;
}
