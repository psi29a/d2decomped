// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's Leap start (FUN_005d9d50) asks FUN_005d9ce0 of the point as sent,
// before the pull-back to aurarange: the caster in a room, the point in that
// room or its near list (FUN_00463740), and that room's level not a town
// (FUN_0061ab00 -> FUN_006426a0) unless the skill is InTown (+5 bit 0).

#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <spawning.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

Level level_of(int id, int world_x) {
    Level level{};
    level.id = id;
    level.world_x = world_x;
    level.world_y = 40;
    level.rooms.resize(1);
    level.rooms[0].x = 0; level.rooms[0].y = 0; level.rooms[0].width = 8; level.rooms[0].height = 8;
    return level;
}

}  // namespace

int main() try {
    using d2d::rules::level_ids::kBloodMoor;
    GameData data;
    Level moor = level_of(kBloodMoor, 100);
    const Level camp = level_of(d2d::rules::level_ids::kRogueEncampment, 92);   // its one room beside the moor's, to the west
    moor.nearby.push_back({ &camp, -8, 0 });

    // The caster at (4, 4) cells in the moor's room.
    assert(leap_point_open(data, moor, 4.f, 4.f, 30, 20, false));        // a point in its own room
    assert(!leap_point_open(data, moor, 4.f, 4.f, -3, 20, false));       // in the camp's room: a town
    assert(leap_point_open(data, moor, 4.f, 4.f, -3, 20, true));         // unless the skill is InTown
    assert(!leap_point_open(data, moor, 4.f, 4.f, -60, 20, false));      // in no near room
    assert(!leap_point_open(data, moor, -20.f, 4.f, 30, 20, false));     // the caster in none of the moor's rooms

    // A non-town neighbour's room is open.
    const Level cave = level_of(kBloodMoor + 6, 92);              // the Den of Evil (8)
    Level field = level_of(kBloodMoor, 100);
    field.nearby.push_back({ &cave, -8, 0 });
    assert(leap_point_open(data, field, 4.f, 4.f, -3, 20, false));
    std::puts("OK: Leap's point in the caster's near rooms, out of town (FUN_005d9ce0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_leap_point_open: %s\n", error.what());
    return 1;
}
