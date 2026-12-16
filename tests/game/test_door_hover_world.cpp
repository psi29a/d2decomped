// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// C->S 0x3d in a World (cmd::DoorHover -> World::door_hover: FUN_0054bf10's
// range gate FUN_00548f80 / FUN_00548ef0, then FUN_005845d0): an open door
// with a monster in its doorway shows S3 (mode 5), and ON again once it's
// clear; its footprint and its 500 ms clock (+0xd4, Door::when) stay; a door
// more than 10 subtiles off on an axis, a shut door and an object without
// IsDoor are left alone; another player in the doorway counts. No game data.
#include <character.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <protocol.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    Level hall;
    hall.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    hall.walk.assign(std::size_t(16 * 5) * std::size_t(16 * 5), 0);
    hall.rooms.push_back({ .x = 0, .y = 0, .width = 16, .height = 16 });
    const auto object = [&](const char* mode, bool door, float x) {
        auto& made = hall.npcs.emplace_back();
        made.root = "objects"; made.mode = mode; made.door = door;
        made.x = x; made.y = 8.1f; made.size_x = 3; made.size_y = 3;
        made.collision = 0b000001;                              // NU blocks; ON and S3 don't
        return int(hall.npcs.size()) - 1;
    };
    const int open = object("ON", true, 8.1f);
    const int shut = object("NU", true, 4.1f);
    const int not_door = object("ON", false, 12.1f);

    Character character;
    character.name = "Hover";
    World world(&test.data, -1, -1);
    world.enter(character);
    world.level = &hall;
    world.fight.enter(&hall);
    auto& actor = *world.actor;
    actor.player.x = 9.1f;                                      // 5 subtiles off the open door
    actor.player.y = 8.1f;
    auto& foe = world.fight.monsters.emplace_back();
    foe.type = 1;
    foe.id = 0x7001;
    foe.mode = "NU";
    foe.set_life_fine(100 << 8);
    foe.unit.shape.pattern = 1;
    const auto stand = [&](float x) { foe.unit.x = x; foe.unit.y = 8.1f; };
    const auto mode = [&](int index) {
        const auto found = world.doors.find({ &hall, index });
        return found == world.doors.end() ? -1 : found->second.mode;
    };

    stand(8.1f);                                                // in the open door's doorway
    world.apply(cmd::DoorHover{ open }, 1000);
    assert(mode(open) == 5 && world.doors.at({ &hall, open }).when == 0 && world.doors.at({ &hall, open }).hovered == 1000);
    assert(!hall.blocked(8.1f, 8.1f, hall.npcs[std::size_t(open)].stamp));   // S3 with no footprint stamped
    world.apply(cmd::DoorHover{ open }, 1100);
    assert(mode(open) == 5 && world.doors.at({ &hall, open }).hovered == 1000);   // taken still: no change
    std::puts("OK: an open door with a monster in its doorway goes to S3 under the cursor, no footprint, no clock");

    stand(2.1f);                                                // out of it
    world.apply(cmd::DoorHover{ open }, 1200);
    assert(mode(open) == 2 && world.doors.at({ &hall, open }).hovered == 1200);
    world.apply(cmd::DoorHover{ open }, 1300);
    assert(mode(open) == 2 && world.doors.at({ &hall, open }).hovered == 1200);
    std::puts("OK: S3 with the doorway clear goes back to ON");

    stand(8.1f);
    actor.player.x = 10.3f;                                     // 11 subtiles off: out of reach
    world.apply(cmd::DoorHover{ open }, 1400);
    assert(mode(open) == 2);
    actor.player.x = 10.1f;                                     // 10: in reach
    world.apply(cmd::DoorHover{ open }, 1500);
    assert(mode(open) == 5);
    std::puts("OK: FUN_00548ef0's reach is 10 subtiles on each axis");

    stand(4.1f);
    actor.player.x = 5.1f;
    world.apply(cmd::DoorHover{ shut }, 1600);
    assert(mode(shut) == -1);                                   // NU: no change, no entry
    stand(12.1f);
    actor.player.x = 13.1f;
    world.apply(cmd::DoorHover{ not_door }, 1700);
    assert(mode(not_door) == -1);
    world.apply(cmd::DoorHover{ 99 }, 1800);
    world.apply(cmd::DoorHover{ -1 }, 1800);
    std::puts("OK: a shut door, an object without IsDoor and a bad index are left alone");

    // Another player in the doorway counts too (mask 0x8180: every unit's own bit), the monster gone.
    stand(2.1f);
    actor.player.x = 9.1f;
    world.apply(cmd::DoorHover{ open }, 1900);
    assert(mode(open) == 2);
    auto& other = world.add_player();
    other.player.x = 8.1f;
    other.player.y = 8.1f;
    world.apply(cmd::DoorHover{ open }, 2000);
    assert(mode(open) == 5);
    std::puts("OK: another player in the doorway counts as well as the one hovering");

    // A first hover past the clock's 2^31 (Door{ was, 0 }, then the hover's
    // time) still starts the door's animation at the hover.
    world.doors.erase({ &hall, open });
    world.apply(cmd::DoorHover{ open }, 0x80000000u);
    const World::Door hovered = world.doors.at({ &hall, open });
    assert(hovered.mode == 5 && hovered.when == 0 && hovered.hovered == 0x80000000u);
    {
        // The tick publishes it (a town the tick can run: test_player_walk_turn's).
        d2d::test::TestData wrap;
        auto& town = wrap.data.town;
        town.id = d2d::rules::level_ids::kRogueEncampment;
        town.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        town.walk.assign(std::size_t(16 * 5) * std::size_t(16 * 5), 0);
        auto& door = town.npcs.emplace_back();
        door.root = "objects"; door.mode = "ON"; door.door = true;
        door.x = 8.1f; door.y = 8.1f; door.size_x = 3; door.size_y = 3;
        World ticked(&wrap.data, 4, 4);
        ticked.doors[{ ticked.level, 0 }] = hovered;
        ticked.npc_states.resize(town.npcs.size());
        ticked.tick({}, 0x80000028u, 0x80000000u);
        assert(ticked.npc_states.at(0).mode == "S3" && ticked.npc_states.at(0).mode_ms == 0x80000000u);
    }
    std::puts("OK: a hover past the clock's 2^31 starts the animation at the hover");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_door_hover_world: %s\n", error.what());
    return 1;
}
