// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Act 5's preset red portals (object 60, InitFn 12, FUN_0054fe70): one made on
// the Frigid Highlands, the Arreat Plateau or the Frozen Tundra leads to
// Abaddon, the Pit of Acheron or the Infernal Pit, and event 11
// (FUN_00581410 -> FUN_0056cf40) opens its twin at that level's type 11
// spawn tile + 3 subtiles. World::init_new_objects opens the pair as the
// object comes up (game slots 14..19, the object hidden: the pair draws it);
// walking into either end comes out by the other. Elsewhere a red portal
// opens nothing of its own. No game data.
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <memory>
#include <utility>

using namespace d2d::game;
using d2d::rules::object_ids::red_portal_destination;

namespace {

void plain(Level& level, int id) {
    level.id = id;
    level.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    level.walk.assign(std::size_t(8 * 5) * std::size_t(8 * 5), 0);
}

Npc& red_portal(Level& level, float x, float y) {
    auto& made = level.npcs.emplace_back();
    made.root = "objects";
    made.object_id = d2d::rules::object_ids::kPermanentPortal;
    made.operate_fn = 15;
    made.x = x; made.y = y;
    return made;
}

}  // namespace

int main() try {
    assert(red_portal_destination(0x6f) == 0x7d && red_portal_destination(0x70) == 0x7e && red_portal_destination(0x75) == 0x7f);
    assert(red_portal_destination(0x6d) == 0 && red_portal_destination(0x78) == 0 && red_portal_destination(0x7d) == 0);
    static_assert(World::portal_object(World::kHellPortals) == 60 && World::portal_object(World::kGamePortals - 1) == 60);
    static_assert(World::portal_object(World::kGamePortals) == 59);   // the players' town portals after them

    GameData data;
    // The three hells, their type 11 spawn tile at (3, 3): its + 3 subtiles, (18, 18), is open.
    for (const int id : { 0x7d, 0x7e, 0x7f }) {
        auto hell = std::make_unique<Level>();
        plain(*hell, id);
        hell->portal_spot = { (18 + 0.5f) / 5, (18 + 0.5f) / 5 };
        data.levels[id] = std::move(hell);
    }
    for (const int from : { 0x6f, 0x70, 0x75 }) {
        Level highlands;
        plain(highlands, from);
        highlands.npcs.emplace_back().root = "objects";             // something else first: the portal is npc 1
        red_portal(highlands, 5.5f, 2.5f);
        World world(&data, -1, -1);
        world.level = &highlands;
        world.init_new_objects();
        const std::size_t pair = World::kHellPortals + 2 * std::size_t(red_portal_destination(from) - 0x7d);
        const auto& here = world.portal[pair];
        const auto& there = world.portal[pair + 1];
        assert(here.level == &highlands && here.x == 5.5f && here.y == 2.5f);
        assert(there.level == data.level(red_portal_destination(from)) && there.x == (18 + 0.5f) / 5 && there.y == (18 + 0.5f) / 5);
        assert(world.npc_states.size() == 2 && world.npc_states[1].hidden && !world.npc_states[0].hidden);
        for (std::size_t other = World::kHellPortals; other < World::kGamePortals; ++other)
            assert(other == pair || other == pair + 1 || !world.portal[other].level);
        world.init_new_objects();                                      // seen once: no second pair
        assert(world.portal[pair].born == here.born);
    }

    // Harrogath's or Nihlathak's Temple's: no pair of their own.
    for (const int elsewhere : { d2d::rules::level_ids::kHarrogath, d2d::rules::level_ids::kNihlathaksTemple }) {
        Level town;
        plain(town, elsewhere);
        red_portal(town, 4.f, 4.f);
        World world(&data, -1, -1);
        world.level = &town;
        world.init_new_objects();
        for (std::size_t slot = World::kHellPortals; slot < World::kGamePortals; ++slot) assert(!world.portal[slot].level);
        assert(world.npc_states.empty() || !world.npc_states[0].hidden);
    }

    // Its hell not built: the object stays, no pair.
    GameData bare;
    Level tundra;
    plain(tundra, 0x75);
    red_portal(tundra, 4.f, 4.f);
    World lonely(&bare, -1, -1);
    lonely.level = &tundra;
    assert(!lonely.red_portal_made(0, 0));
    for (std::size_t slot = World::kHellPortals; slot < World::kGamePortals; ++slot) assert(!lonely.portal[slot].level);
    std::puts("test_red_portals: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_red_portals: %s\n", error.what());
    return 1;
}
