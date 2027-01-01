// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A waypoint's arrival is on its waypoint: FUN_00584f60 asks FUN_0061b060 for spawn index 0xd (a town)
// or 0, and FUN_0066b2b0 answers both with FUN_0066ad80's waypoint preset, tile * 5 + 3 subtiles.
// Needs the game's MPQs.
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

namespace fs = std::filesystem;
using namespace d2d::game;

// Rides the route on each seed and measures how far from the waypoint each arrival lands.
int main() try {
    const char* root = std::getenv("D2_MPQ_DIR");
    if (!root || !fs::exists(fs::path(root) / "d2data.mpq")) {
        std::puts("SKIP: no d2data.mpq in D2_MPQ_DIR");
        return D2D_TEST_SKIPPED;
    }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(root, patch ? fs::path(patch) : fs::path{}, 1);
    assert(data);
    if (!data->patched) {
        std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)");
        return D2D_TEST_SKIPPED;
    }
    // Each act's town (twice over, so every one is also arrived at from another), and waypoints outside them.
    constexpr int kRoute[] = { 3, 1, 40, 1, 75, 40, 103, 75, 109, 103, 1, 6, 35, 42, 48, 78, 101, 107, 112, 129, 109, 1 };
    int failures = 0;
    for (const std::uint32_t seed : { 1U, 3U, 9U, 16U }) {          // the camp's four layouts
        set_map_seed(*data, seed, 0);
        World world(&*data, -1, -1);
        auto& player = *world.players.front();
        world.act_as(player);
        for (auto& byte : player.character.header.waypoints[0]) byte = 0xff;
        for (const int id : kRoute) {
            const auto& npcs = world.level->npcs;
            const auto from = std::ranges::find(npcs, d2d::rules::operate_fn::kWaypoint, &Npc::operate_fn);
            assert(from != npcs.end());
            world.apply(cmd::Waypoint{ int(from - npcs.begin()), id }, 1000);
            assert(world.level->id == id);
            const auto landed = std::ranges::find(world.level->npcs, d2d::rules::operate_fn::kWaypoint, &Npc::operate_fn);
            assert(landed != world.level->npcs.end());
            const float apart = std::hypot(player.player.x - landed->x, player.player.y - landed->y);
            if (apart > 2.f) {
                std::printf("seed %u level %d: arrived %.1f cells from the waypoint (%.1f, %.1f)\n", seed, id, apart, landed->x, landed->y);
                ++failures;
            }
        }
    }
    if (failures) { std::printf("FAIL: %d arrivals off the waypoint\n", failures); return 1; }
    std::puts("OK: every arrival is on its waypoint");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_waypoint_arrival: %s\n", error.what());
    return 1;
}
