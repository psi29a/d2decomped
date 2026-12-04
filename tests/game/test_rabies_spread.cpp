// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Rabies' disease (do 121, FUN_005c8ad0): FUN_005c7db0 puts the rabies state on the unit for the poison's length, once
// (FUN_005c7b10), and its rabiesplague (FUN_005c7ce0) rides it (do 30, FUN_005b0010), sending a rabiescontagion every
// Param1 frames to a point within Param2 subtiles; a contagion that strikes a monster with more than 9 frames left of
// the first unit's state, and no more than the poison's length, infects it till that same end (hit 53, FUN_005aca50)
// and poisons it for those frames (dmg 11, FUN_005ad530); with fewer it ends unstruck.
// Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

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
    auto made = new_character(*data, d2d::d2s::kDruid, "Wolf", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kDruid;
    character.name = "Wolf";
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
    auto& fight = world.fight;
    const auto& rabies = *data->skills.get(data->skills.by_name.at("Rabies"));
    constexpr int kLevel = 10;
    fight.skill_level = [&](int id) { return id == rabies.id ? kLevel : 0; };
    fight.skill_base = fight.skill_level;
    std::uint32_t now = 40000;
    world.tick({}, now, now - 40);
    fight.monsters.clear();
    auto& actor = *world.actor;
    actor.pets.clear();

    // A ring of zombies round the first, all held where they stand.
    d2d::rules::Rng make_rng{ 3 };
    const float centre_x = actor.player.x + 6, centre_y = actor.player.y;
    const auto zombie = [&](float x, float y) {
        fight.add_monster(make_monster(*data, int(data->monsters.by_id.at("zombie1")), x, y, make_rng, 0));
        auto& made_one = fight.monsters.back();
        made_one.hit_points = made_one.stats.hit_points = 100000;
        made_one.set_life_fine(100000 * 256);
        made_one.frozen_until = 0xffffffffu;
    };
    zombie(centre_x, centre_y);
    for (int way = 0; way < 8; ++way)
        zombie(centre_x + 0.7f * std::cos(float(way) * 0.785f), centre_y + 0.7f * std::sin(float(way) * 0.785f));
    const int first_id = fight.monsters[0].id;
    const int length = d2d::rules::elem_length(data->skills, rabies, fight.calc_env(), kLevel);
    assert(length > 9);

    // The first: its state for the length, one plague riding it; a second infection while it's on makes none.
    fight.rabies_infect(0, length, rabies, kLevel, now);
    fight.rabies_infect(0, length, rabies, kLevel, now);
    const auto infected_till = [&](const Monster& monster) -> std::uint32_t {
        for (const auto& state : monster.states)
            if (state.skill == rabies.id) return state.until;
        return 0;
    };
    const std::uint32_t first_end = infected_till(fight.monsters[0]);
    assert(first_end == now + std::uint32_t(length) * 40);
    assert(std::ranges::count(fight.pending, first_id, &Missile::infected) == 1);
    std::printf("rabies: the first infected till %u (%d frames)\n", first_end, length);

    // It spreads: a ringed zombie struck by a contagion takes the state till the first's end, poisoned.
    int spread = 0;
    for (int frame = 0; frame < 80 && spread == 0; ++frame) {
        now += 40;
        world.tick({}, now, now - 40);
        for (std::size_t k = 1; k < fight.monsters.size(); ++k)
            if (const auto till = infected_till(fight.monsters[k]); till != 0) {
                assert(till <= first_end && till + 40 > first_end - 40 * 2);   // the first's end, to the frame
                assert(fight.monsters[k].poison_until > now);
                ++spread;
            }
    }
    std::printf("rabies: %d caught it by frame %u\n", spread, (now - 40000) / 40);
    assert(spread > 0);
    assert(std::ranges::any_of(fight.missiles, [&](const Missile& missile) { return missile.infected >= 0 && missile.infected != first_id; }));

    // A contagion with 9 frames or fewer left ends unstruck: no state, no blow.
    {
        const auto& contagion_row = data->missiles.at("rabiescontagion");
        zombie(centre_x + 3, centre_y + 3);
        const std::size_t late = fight.monsters.size() - 1;
        Missile late_one;
        late_one.info = &contagion_row;
        late_one.skill = rabies.id;
        late_one.level = kLevel;
        late_one.friendly = true;
        late_one.caster = actor.id;
        late_one.data = now / 40 + 9;
        const auto life = fight.monsters[late].life_fine();
        const bool ended = fight.skill_missile_hits(late_one, late, now);
        assert(ended);
        assert(infected_till(fight.monsters[late]) == 0 && fight.monsters[late].life_fine() == life && fight.monsters[late].poison_until == 0);
    }
    std::puts("rabies spread ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_rabies_spread: %s\n", error.what());
    return 1;
}
