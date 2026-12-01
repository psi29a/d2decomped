// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A blocked path ends mid-turn (FUN_00650840), then the player tick
// advances the facing without stepping the path again (FUN_00463390).

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <missiles.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData fixture;
    constexpr int kTiles = 16, kWidth = kTiles * 5, kStart = 20;
    constexpr int kClass = 0;
    auto& town = fixture.data.town;
    town.id = d2d::rules::level_ids::kRogueEncampment;
    town.ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
    town.walk.assign(kWidth * kWidth, 0);
    town.walk.at(kStart * kWidth + kStart + 1) = 1;
    fixture.data.walk_velocity[kClass] = 16;   // one subtile per frame

    World world(&fixture.data, 4, 4);
    auto& walker = *world.actor;
    walker.character.character_class = kClass;
    walker.running = false;
    auto& player = walker.player;
    const Fine start_x = Fine::centre(kStart), start_y = Fine::centre(kStart);
    const Fine end_x = Fine::centre(kStart + 1);
    player.x = start_x;
    player.y = start_y;
    face(player, missile_direction(32, 16));
    walker.target_x = player.goal_x = float(end_x);
    walker.target_y = player.goal_y = float(start_y);
    player.path = { { float(end_x), float(start_y) } };
    player.walking = true;

    world.tick({}, kTickMs, 0);
    assert(!player.walking && player.x.raw == start_x.raw && player.y.raw == start_y.raw);
    assert(player.facing.goal == 56 && player.facing.now == 40);
    world.tick({}, 2 * kTickMs, kTickMs);
    assert(player.facing.now == 48);
    world.tick({}, 3 * kTickMs, 2 * kTickMs);
    assert(player.facing.now == 56 && player.dir == missile_direction(56, 16));
    assert(player.x.raw == start_x.raw && player.y.raw == start_y.raw);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_player_walk_turn: %s\n", error.what());
    return 1;
}
