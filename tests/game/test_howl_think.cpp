// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Howl (FUN_005ddd00) drops the monster's think events and files one next frame (FUN_00540e60(2, 0), then
// FUN_005417d0): it goes to the bucket's tail (FUN_005416b0), behind a breath's run already filed there. So
// no older think stays recorded to run ahead of that run (file_breath_run).
// Zero-MPQ regression test using d2d::test::TestData (made-up rows, so it runs in CI).

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

// Howl on a monster with an older think recorded (FUN_005ddd00): the record goes.
int main() try {
    d2d::test::TestData test;
    auto& zombie = test.monster(0, "zombie1");
    zombie.can_walk = zombie.switch_ai = true;                       // FUN_00623470: only such a monster takes it
    test.mon_level(1, 100, 0, 0, 0);
    test.state("terror");
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    world.fight.enter(&open);
    Monster monster;
    monster.type = 0;
    monster.id = 100;
    monster.hit_points = monster.stats.hit_points = 100;
    constexpr std::uint32_t kNow = 1000 * 40;
    monster.next_act = kNow + 40;
    monster.scheduled_older_think_ms = kNow + 40;                    // a think pending as a mode queued its events
    world.fight.howl_run(monster, 100, kNow);
    assert(monster.next_act == kNow + 40 && !monster.scheduled_older_think_ms);
    std::printf("OK: Howl's think is filed behind what's already due\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
