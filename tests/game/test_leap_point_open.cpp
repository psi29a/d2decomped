// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's Leap start (FUN_005d9d50) asks FUN_005d9ce0 of the point as sent,
// before the pull-back to aurarange: the caster in a room, the point in that
// room or its near list (FUN_00463740), and that room's level not a town
// (FUN_0061ab00 -> FUN_006426a0) unless the skill is InTown (+5 bit 0).

#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

constexpr int kLeapSkill = 1;

// A refused start (FUN_005d9ce0 -> FUN_005d9d50 returning 0) makes FUN_0056f640 return before the cost
// (FUN_0056bfe0): Fight::cast_missile turns it down with no mana spent and no cast mode.
void check_cast() {
    GameData data;
    data.skills.rows = {
        { .id = 0, .name = "Attack", .srvdofunc = d2d::rules::ServerDoFunction::kAttack, .anim = "A1", .range = "h2h" },
        { .id = kLeapSkill, .name = "Leap", .srvstfunc = d2d::rules::ServerStartFunction::kLeap,
          .srvdofunc = d2d::rules::ServerDoFunction::kLeap, .anim = "SC", .mana = 3 },
    };
    World world{ &data, 5, 5 };
    Level field;
    field.id = d2d::rules::level_ids::kBloodMoor;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(80 * 80, 0);
    world.level = &field;
    world.fight.enter(&field);
    world.fight.skill_level = [](int) { return 1; };
    auto& actor = *world.actor;
    actor.character.stats.values[d2d::d2s::kMana] = 20 * 256;
    actor.player.x = 4.5f;
    actor.player.y = 4.5f;
    assert(!world.fight.cast_missile(kLeapSkill, 60.f, 4.5f, 1000));       // past the level's rooms
    assert(actor.character.stats.get(d2d::d2s::kMana) == 20 * 256 && actor.pmode < 0);
    assert(world.fight.cast_missile(kLeapSkill, 6.5f, 4.5f, 1000));        // in the caster's room: it starts and pays
    assert(actor.character.stats.get(d2d::d2s::kMana) == 17 * 256 && actor.pmode >= 0);
}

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
    check_cast();
    std::puts("OK: Leap's point in the caster's near rooms, out of town (FUN_005d9ce0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_leap_point_open: %s\n", error.what());
    return 1;
}
