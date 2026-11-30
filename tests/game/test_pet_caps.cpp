// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The player's pet caps follow its skill levels (FUN_00575900 ->
// FUN_00575850): a lower Raise Skeleton level lowers the skeletons' cap
// (its petmax) and the oldest go first; no skill naming the type leaves
// them (a ponytail: game.exe takes PetType basemax there). Needs the 1.14d
// game data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kNecromancer, "Bones", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Bones";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    const auto& raise = *data->skills.get(data->skills.by_name.at("Raise Skeleton"));
    int level = 10;
    world.fight.skill_level = [&](int id) { return id == raise.id ? level : 0; };
    world.fight.skill_base = world.fight.skill_level;
    auto& actor = *world.actor;
    actor.pets.clear();
    const auto env = world.fight.calc_env();
    const auto cap_at = [&](int lvl) { return std::max(d2d::rules::eval_calc(data->skills, raise.petmax, env, raise.id, lvl), 1); };
    const int type = data->monsters.row(raise.summon);
    assert(type >= 0);
    std::vector<int> ids;
    for (int made_count = 0; made_count < cap_at(10); ++made_count)
        ids.push_back(world.fight.summon_one(raise, type, level, env, actor.player.x, actor.player.y, 40000));
    assert(int(actor.pets.size()) == cap_at(10) && cap_at(10) > cap_at(4));
    level = 4;
    world.fight.pets_recap();
    assert(int(actor.pets.size()) == cap_at(4));
    for (std::size_t kept = 0; kept < actor.pets.size(); ++kept)   // the oldest went
        assert(actor.pets[kept].monster.id == ids[ids.size() - actor.pets.size() + kept]);
    level = 0;
    world.fight.pets_recap();
    assert(int(actor.pets.size()) == cap_at(4));
    std::printf("OK: skeletons cut from %d to %d as Raise Skeleton drops from 10 to 4\n", cap_at(10), cap_at(4));
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_caps: %s\n", error.what());
    return 1;
}
