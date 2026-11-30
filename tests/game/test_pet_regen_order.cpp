// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A pet's regeneration (its unit event 3) comes after every hit on it in a frame (FUN_005414d0: missiles' events,
// class 2, before the monsters', class 1): a raised skeleton with a regeneration, struck by a monster's missile,
// gains nothing that frame (the hit refiles event 3 a frame on), so its life only falls. Needs the game data;
// SKIPs without it.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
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
#include <stdexcept>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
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
    world.enter(std::move(character));
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    {
        auto& rooms = world.fight.spawning.levels[&open];                   // its rooms in play: a missile flies only in them
        rooms.rooms_up.assign(open.rooms.size(), true);
        rooms.room_seeds.clear();
        for (std::size_t room = 0; room < open.rooms.size(); ++room) rooms.room_seeds.push_back(d2d::rules::Rng{ std::uint32_t(room + 1) });
    }
    const auto& raise = *data->skills.get(data->skills.by_name.at("Raise Skeleton"));
    world.fight.skill_level = [&](int id) { return id == raise.id ? 1 : 0; };
    world.fight.skill_base = world.fight.skill_level;
    // A clear spot in the moor's rooms for the player, the skeleton 3 cells east.
    const auto clear = [&](float x, float y) {
        for (int sub_x = -10; sub_x <= 30; ++sub_x)
            for (int sub_y = -10; sub_y <= 10; ++sub_y)
                if (open.blocked(x + float(sub_x) / 5, y + float(sub_y) / 5, 0xff) || room_of(open, x + float(sub_x) / 5, y + float(sub_y) / 5) < 0) return false;
        return true;
    };
    float spot_x = -1, spot_y = -1;
    for (int cell_y = 2; cell_y < int(open.ds1.height()) - 2 && spot_x < 0; ++cell_y)
        for (int cell_x = 2; cell_x < int(open.ds1.width()) - 7 && spot_x < 0; ++cell_x)
            if (clear(float(cell_x) + 0.5f, float(cell_y) + 0.5f)) { spot_x = float(cell_x) + 0.5f; spot_y = float(cell_y) + 0.5f; }
    if (spot_x < 0) throw std::runtime_error("no clear spot");
    auto& actor = *world.actor;
    actor.player.x = spot_x; actor.player.y = spot_y;
    actor.target_x = actor.player.goal_x = spot_x; actor.target_y = actor.player.goal_y = spot_y;
    std::uint32_t now = 40000;
    world.tick({}, now, now - 40);
    world.fight.monsters.clear();
    world.fight.summon_one(raise, int(data->monsters.by_id.at(raise.summon)), 1, world.fight.calc_env(), actor.player.x + 3, actor.player.y, now, -1);
    if (actor.pets.size() != 1) throw std::runtime_error("no skeleton");
    const auto spike = data->missiles.find("spike1");
    if (spike == data->missiles.end()) throw std::runtime_error("no spike1 row");
    bool struck = false;
    for (int attempt = 0; attempt < 20 && !struck; ++attempt) {
        auto& pet = actor.pets.front().monster;
        pet.unit.walking = false; pet.unit.path.clear();
        pet.stats.regen = 256 * 1000;                                       // a thousand points a frame: it would fill at once
        pet.set_life_fine(pet.max_life_fine() / 2);
        pet.regen_from = now;                                               // its event 3 already running
        const int before = pet.life_fine();
        // A monster's spike, a subtile short of it and flying at it, its owner no unit here (alignment 0).
        auto& shot = world.fight.missiles.emplace_back();
        shot.info = &spike->second;
        shot.x = float(pet.unit.x) - 0.3f; shot.y = pet.unit.y;
        shot.velocity_x = 8; shot.velocity_y = 0;
        shot.born = now; shot.dies = now + 40 * 40;
        shot.owner = 999999; shot.owner_align = 0;
        shot.src.level = 1; shot.src.to_hit = shot.src.to_hit2 = 100000;
        shot.src.a1_min = shot.src.a2_min = 1; shot.src.a1_max = shot.src.a2_max = 2;
        now += 40;
        world.tick({}, now, now - 40);
        struck = pet.regen_from > now;                                      // a hit this frame refiled its event 3
        if (struck) {
            std::printf("struck: life %d -> %d of %d (256ths)\n", before, pet.life_fine(), pet.max_life_fine());
            std::fflush(stdout);
            assert(pet.life_fine() < before);
        }
        world.fight.missiles.clear();
    }
    assert(struck);
    std::puts("OK: a pet struck by a missile gains no regeneration that frame (FUN_005414d0's class order)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_regen_order: %s\n", error.what());
    return 1;
}
