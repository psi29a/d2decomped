// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Thunder Storm's start (srvstfunc 13, FUN_005c91c0) sets the skill record's
// +0x18 to -1 on every cast: the last struck unit's id (storm_last) the
// periodic do's ring pick goes past (FUN_005ca4d0). A recast starts it over.

#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    GameData data;
    data.skills.rows = {
        { .id = 0, .name = "Attack", .srvdofunc = d2d::rules::ServerDoFunction::kAttack, .anim = "A1", .range = "h2h" },
        { .id = 1, .name = "Thunder Storm", .srvstfunc = d2d::rules::ServerStartFunction::kThunderStorm,
          .srvdofunc = d2d::rules::ServerDoFunction::kThunderStorm, .anim = "SC", .mana = 3 },
    };
    data.skills.rows[1].aurastate = "thunderstorm";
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
    actor.storm_last = 42;                                          // a bolt struck unit 42 under the last cast
    assert(world.fight.cast(1, 1000));
    assert(actor.storm_last == -1);
    assert(actor.character.stats.get(d2d::d2s::kMana) == 17 * 256);
    std::puts("OK: Thunder Storm's start sets the last struck id back to -1 (FUN_005c91c0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_thunder_storm_start: %s\n", error.what());
    return 1;
}
