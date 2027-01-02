// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Betrayal of Harrogath done, the Halls of Pain waypoint not taken: the join
// sets data +0x89 (FUN_0058b990, 0x58b9de) and Anya's think in Harrogath
// opens her red portal to Nihlathak's Temple again (FUN_0058bc80), once, at
// her second think: the first (2 frames after her room comes up) only homes
// her and stands 20 frames (FUN_005e6800). With the waypoint, or out of
// act 5, it stays shut. No game data.
#include <act5/betrayal.hpp>
#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quest.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <utility>

using namespace d2d::game;
using d2d::rules::BetrayalQuest;

namespace {

void plain(Level& level, int id) {
    level.id = id;
    level.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    level.walk.assign(std::size_t(8 * 5) * std::size_t(8 * 5), 0);
}

// The level's NPC states, each one's first think filed at `now_ms` (its room up: World::tick).
void rooms_up(World& world, const Level& level, std::uint32_t now_ms) {
    world.npc_states.assign(level.npcs.size(), UnitState{});
    for (auto& state : world.npc_states) file_first_think(state, now_ms);
}

}  // namespace

int main() try {
    constexpr int kHallsWaypoint = 37;
    constexpr std::uint32_t kSecondThink = (2 + 20) * kTickMs;   // first think 2 frames on, then its stand of 20
    GameData data;
    data.waypoint_levels[4].push_back({ .waypoint = kHallsWaypoint, .level = d2d::rules::level_ids::kHallsOfPain });
    auto temple = std::make_unique<Level>();
    plain(*temple, d2d::rules::level_ids::kNihlathaksTemple);
    const Level* temple_at = temple.get();
    data.levels[d2d::rules::level_ids::kNihlathaksTemple] = std::move(temple);
    Level harrogath;
    plain(harrogath, d2d::rules::level_ids::kHarrogath);
    auto& anya = harrogath.npcs.emplace_back();
    anya.hc_idx = BetrayalQuest::kAnya;
    anya.x = 3; anya.y = 3;
    Level frigid;
    plain(frigid, d2d::rules::level_ids::kHarrogath + 1);

    for (const bool has_waypoint : { false, true }) {
        World world(&data, -1, -1);
        world.level = &harrogath;
        rooms_up(world, harrogath, 0);
        d2d::rules::quest::set(world.quests(), BetrayalQuest::kQuest, 0);   // done
        if (has_waypoint) world.set_waypoint(kHallsWaypoint);
        world.act5_join();
        assert(world.betrayal.state == 5 && world.betrayal.portal_again == !has_waypoint);
        world.act5_update(kSecondThink - 1);                          // her home think's stand
        assert(world.portal[World::kTemplePortal].level == nullptr && world.betrayal.portal_again == !has_waypoint);
        world.act5_update(kSecondThink);
        const auto& in_town = world.portal[World::kTemplePortal];
        const auto& in_temple = world.portal[World::kTemplePortal + 1];
        assert((in_town.level == &harrogath) == !has_waypoint && (in_temple.level == temple_at) == !has_waypoint);
        assert(!world.betrayal.portal_again);
    }
    // Anya not on this level (out of town): kept for her think in town.
    World away(&data, -1, -1);
    away.level = &frigid;
    d2d::rules::quest::set(away.quests(), BetrayalQuest::kQuest, 0);
    away.act5_join();
    away.act5_update(0);
    assert(away.betrayal.portal_again && away.portal[World::kTemplePortal].level == nullptr);
    constexpr std::uint32_t kInTown = 1000;
    away.level = &harrogath;
    rooms_up(away, harrogath, kInTown);
    away.act5_update(kInTown);
    assert(away.betrayal.portal_again);
    away.act5_update(kInTown + kSecondThink);
    assert(!away.betrayal.portal_again && away.portal[World::kTemplePortal].level == &harrogath);
    std::puts("OK: a done Betrayal without the Halls of Pain waypoint opens Anya's portal again at her second think");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_anya_portal_again: %s\n", error.what());
    return 1;
}
