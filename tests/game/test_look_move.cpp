// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's walk under a look (a Druid's wolf or bear: GameData::disguise_of): its animation base is the look's
// MonStats walk / run base (FUN_006213d0's type 1: +0x36, +0x38 in RN), its velocity the look's Velocity
// (FUN_00621360's type 1: +0x32); with none, its class's (0xd5 / 0x65, CharStats WalkVelocity). No game data.

#include <combat.hpp>
#include <gamedata.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <optional>

int main() try {
    d2d::game::GameData data;
    data.walk_velocity = { 6, 6, 6, 6, 6, 6, 6 };
    data.monsters.types.resize(3);
    data.monsters.types[2].velocity = 8;
    data.monsters.types[2].walk_base = 0x100;
    data.monsters.types[2].run_base = 0x180;
    const std::optional<d2d::game::GameData::Disguise> wolf = d2d::game::GameData::Disguise{ 2, "WL" }, none;
    assert(data.move_anim_base(none, false) == 0xd5 && data.move_anim_base(none, true) == 0x65);
    assert(data.move_anim_base(wolf, false) == 0x100 && data.move_anim_base(wolf, true) == 0x180);
    assert(data.move_velocity(none, 5) == 6 && data.move_velocity(wolf, 5) == 8);
    assert(d2d::rules::moving_anim_rate_base(0x100, 150) == 0x180);
    assert(d2d::rules::moving_anim_rate_base(0x100, 10) == 0x100 * 25 / 100);    // the walk % at least 25
    assert(d2d::rules::moving_anim_rate(true, 100) == d2d::rules::moving_anim_rate_base(0x65, 100));
    std::puts("OK: a look walks at its MonStats base and velocity (FUN_006213d0, FUN_00621360)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_look_move: %s\n", error.what());
    return 1;
}
