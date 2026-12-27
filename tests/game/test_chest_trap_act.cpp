// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Chest traps by the level they're on: trap 8's undead family and its veto take
// the level's act (FUN_005474c0, FUN_00582250), and trap 5 / 7's small fire is
// made only when the subtile east is in the chest's room (FUN_00582380).
// Made-up rows (test_data.hpp) on a synthetic level: the rules, not the
// game's numbers.

#include <character.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <spawning.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

int main() try {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    constexpr int kMummy = 96;                            // act 2's trap 8 family (96..100)
    fixture.monster(kMummy, "mummy");
    fixture.mon_level(1, 100, 1, 1, 1);
    Level waste;
    waste.id = d2d::rules::level_ids::kRockyWaste;
    waste.ds1 = d2d::ds1::Map(16, 16, 1, 1);              // two 8-tile rooms a side: the first's east edge at x 8
    waste.walk.assign(80 * 80, 0);
    Character character;
    character.name = "Headless";
    World world(&data, -1, -1);
    world.enter(character);
    world.level = &waste;
    world.fight.enter(&waste);
    auto& spawning = world.fight.spawning.levels[&waste];
    spawning.rooms_up.assign(4, true);
    spawning.room_seeds.assign(4, {});
    const std::uint32_t now = 1000 * kTickMs;

    world.spring_trap(5, 4.f, 4.f, 8, now);
    assert(world.fires.size() == 2);
    world.fires.clear();
    world.spring_trap(7, 7.9f, 4.f, 8, now);              // a subtile east is the next room
    assert(world.fires.size() == 1);                      // the old port made both
    std::puts("OK: a chest on its room's east edge gets no small fire");

    // Act 2's family is the mummies: a region of them alone arms trap 8, and they rise.
    for (auto& region : waste.region) region = { kMummy + 2 };
    world.arm_trap(8, 4.f, 4.f, 8, now);
    assert(world.traps.size() == 1);                      // the old port vetoed it, reading act 1's family
    const auto monsters_before = world.fight.monsters.size();
    world.spring_trap(8, 4.f, 4.f, 8, now);
    assert(world.fight.monsters.size() > monsters_before);
    std::puts("OK: trap 8 in act 2 raises that act's family");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_chest_trap_act: %s\n", error.what());
    return 1;
}
