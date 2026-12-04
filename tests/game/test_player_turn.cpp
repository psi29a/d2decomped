// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's skill at a point turns its facing a step a frame (Fight::turn_toward): the client's start at a
// point (FUN_004c6f40 -> FUN_00621c00 -> FUN_00649ef0 with snap 0) leaves FUN_006485f0's goal and step, and
// FUN_00463390 turns it each frame (FUN_00648640) in the cast's mode too. A direct cast at the player's own
// spot leaves the facing as it was.
// Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <missiles.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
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
    auto made = new_character(*data, d2d::d2s::kSorceress, "Turner", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Turner";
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
    const int fire_bolt = data->skills.by_name.at("Fire Bolt");
    fight.skill_level = [&](int id) { return id == fire_bolt ? 1 : 0; };
    fight.skill_base = fight.skill_level;
    std::uint32_t now = 40000;
    world.tick({}, now, now - 40);
    fight.monsters.clear();
    auto& actor = *world.actor;
    actor.character.stats.values[d2d::d2s::kMana] = 200 << 8;
    actor.player.walking = false;
    face(actor.player, 4);                                              // south

    // North (world y less): the goal is set, the drawn facing still south; it turns over the next frames, cast or not.
    const float to_x = actor.player.x, to_y = actor.player.y - 4;
    const auto tick = [&] { now += 40; world.tick({}, now, now - 40); };
    world.apply(cmd::UseSkill{ .skill = fire_bolt, .x = to_x, .y = to_y, .left = true }, now);
    assert(actor.pmode >= 0);                                          // the cast's mode
    assert(actor.player.facing.goal != actor.player.facing.now);
    // The goal: game.exe's 64-step aim at the target subtile's centre (FUN_0064fc60: rules::aim_direction), drawn in 16.
    const auto fine = [](float cells) { return (std::uint32_t(int(std::floor(cells * 5))) << 16) + 0x8000; };
    assert(actor.player.facing.goal == d2d::rules::aim_direction(actor.player.x.raw, actor.player.y.raw, fine(to_x), fine(to_y)));
    const int north = missile_direction(actor.player.facing.goal, 16);
    assert(north != 4 && actor.player.dir != north);
    std::vector<int> drawn{ actor.player.dir };
    for (int frame = 0; frame < 16 && actor.player.dir != north; ++frame) {
        tick();
        drawn.push_back(actor.player.dir);
    }
    std::printf("player turn: south to north over %zu frames\n", drawn.size());
    assert(actor.player.dir == north);
    assert(drawn.size() > 2);                                          // a turn, not a set

    // A direct (touch or pad) cast at its own spot: no turn (d2d's direct casts, World::direct_casts).
    world.direct_casts = true;
    while (actor.pmode >= 0) tick();
    face(actor.player, 4);
    const auto before = actor.player.facing;
    world.apply(cmd::UseSkill{ .skill = fire_bolt, .x = actor.player.x, .y = actor.player.y, .left = true, .direct = true }, now);
    assert(actor.player.facing.goal == before.goal && actor.player.dir == 4);
    std::puts("player turn ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_player_turn: %s\n", error.what());
    return 1;
}
