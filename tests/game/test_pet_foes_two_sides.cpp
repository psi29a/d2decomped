// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Two players' pet foes (Fight::world): each side's pets are rebound to its own foes only (rebind_pet_foes over
// pets .. pets_end). The first player's rebind after pets_turn used to run on into the second player's pet foes,
// find none of them among its own pets and mark them dead, so a monster's missile flew through the second
// player's skeleton that frame. Here it strikes it. Needs the game data; SKIPs without it.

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
#include <memory>
#include <stdexcept>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

auto made_character(const GameData& data, int character_class, const char* name, d2d::rules::Rng& rng) -> Character {
    auto made = new_character(data, character_class, name, false, true, rng);
    Character character;
    character.character_class = character_class;
    character.name = name;
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    return character;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(made_character(*data, d2d::d2s::kNecromancer, "First", rng));
    auto& first = world->lead();
    auto& second = world->add_player();
    second.own_screen = true;
    world->act_as(second);
    world->take_character(made_character(*data, d2d::d2s::kNecromancer, "Second", rng));
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    {
        auto& rooms = world->fight.spawning.levels[&open];                  // its rooms in play: a missile flies only in them
        rooms.rooms_up.assign(open.rooms.size(), true);
        rooms.room_seeds.clear();
        for (std::size_t room = 0; room < open.rooms.size(); ++room) rooms.room_seeds.push_back(d2d::rules::Rng{ std::uint32_t(room + 1) });
    }
    auto& fight = world->fight;
    const auto& raise = *data->skills.get(data->skills.by_name.at("Raise Skeleton"));
    fight.skill_level = [&](int id) { return id == raise.id ? 1 : 0; };
    fight.skill_base = fight.skill_level;
    // A clear spot in the moor's rooms: both players on it, the second's skeleton 3 cells east.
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
    const auto place = [&](auto& hero) {
        hero.player.x = spot_x; hero.player.y = spot_y;
        hero.target_x = hero.player.goal_x = spot_x; hero.target_y = hero.player.goal_y = spot_y;
    };
    place(first);
    place(second);
    std::uint32_t now = 40000;
    world->act_as(first);
    world->tick({}, now, now - 40);
    fight.monsters.clear();
    world->act_as(second);
    fight.summon_one(raise, int(data->monsters.by_id.at(raise.summon)), 1, fight.calc_env(), second.player.x + 3, second.player.y, now, -1);
    if (!first.pets.empty() || second.pets.size() != 1) throw std::runtime_error("no skeleton for the second player");
    world->act_as(first);
    const auto spike = data->missiles.find("spike1");
    if (spike == data->missiles.end()) throw std::runtime_error("no spike1 row");
    bool struck = false;
    for (int attempt = 0; attempt < 20 && !struck; ++attempt) {
        auto& pet = second.pets.front().monster;
        pet.unit.walking = false; pet.unit.path.clear();
        const int before = pet.life_fine();
        // A monster's spike, a subtile short of the skeleton and flying at it, its owner no unit here (alignment 0).
        auto& shot = fight.missiles.emplace_back();
        shot.info = &spike->second;
        shot.x = float(pet.unit.x) - 0.3f; shot.y = pet.unit.y;
        shot.velocity_x = 8; shot.velocity_y = 0;
        shot.born = now; shot.dies = now + 40 * 40;
        shot.owner = 999999; shot.owner_align = 0;
        shot.src.level = 1; shot.src.to_hit = shot.src.to_hit2 = 100000;
        shot.src.a1_min = shot.src.a2_min = 1; shot.src.a1_max = shot.src.a2_max = 2;
        now += 40;
        world->tick({}, now, now - 40);
        struck = pet.life_fine() < before;
        fight.missiles.clear();
    }
    assert(struck);
    std::puts("OK: the second player's pet foe stays alive through the first's rebind; a missile strikes it");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pet_foes_two_sides: %s\n", error.what());
    return 1;
}
