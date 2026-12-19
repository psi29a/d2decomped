// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A missile row's ProgSound (+0x34) plays only where a client function plays it: Meteor's centre (do 9,
// FUN_004d39c0) once at age CltParam1 - 2; a moltenboulder (do 47, FUN_004d5950: on a bounce) not on a loop of
// its animation, as d2d once played it. No game data: made-up rows (test_data.hpp).

#include <ai/units.hpp>
#include <cues.hpp>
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

int main() try {
    constexpr int kImpact = 71, kRoll = 72;
    d2d::test::TestData test;
    auto& centre_row = test.data.missiles["meteorcenter"];
    centre_row.name = "meteorcenter"; centre_row.range = 60; centre_row.clt_do = 9; centre_row.prog_sound = kImpact;
    centre_row.clt_params = { 59, 25, 15, 0, 0 }; centre_row.anim_len = 17;
    auto& boulder_row = test.data.missiles["moltenboulder"];
    boulder_row.name = "moltenboulder"; boulder_row.range = 60; boulder_row.clt_do = 47; boulder_row.prog_sound = kRoll;
    boulder_row.anim_len = 10;
    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    world.level = &open;
    auto& fight = world.fight;
    fight.enter(&open);
    const std::uint32_t start = 400000;
    auto& centre = fight.missiles.emplace_back();
    centre.info = &centre_row; centre.x = 8.f; centre.y = 8.f; centre.born = start; centre.dies = start + 60 * 40;
    centre.visual_only = true; centre.clt_light_to = 6;
    auto& boulder = fight.missiles.emplace_back();
    boulder.info = &boulder_row; boulder.x = 6.f; boulder.y = 8.f; boulder.born = start; boulder.dies = start + 60 * 40;
    boulder.visual_only = true;
    int impacts = 0, rolls = 0;
    std::uint32_t impact_at = 0;
    for (std::uint32_t frame = 0; frame < 60; ++frame) {
        const std::uint32_t now = start + frame * 40;
        world.cues.due.clear();
        fight.world(true, now, 0.04f, Crowd{});
        for (const auto& cue : world.cues.due) {
            if (cue.sound == kImpact) { ++impacts; impact_at = (now - start) / 40; }
            if (cue.sound == kRoll) ++rolls;
        }
    }
    std::fprintf(stderr, "meteor impact %d time(s), at age %u; boulder roll %d\n", impacts, impact_at, rolls);
    assert(impacts == 1 && impact_at == 57 && rolls == 0);
    std::puts("OK: ProgSound only where a client function plays it");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_prog_sound: %s\n", error.what());
    return 1;
}
