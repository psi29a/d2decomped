// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Frozen Anya's unit stays (frozen_kept, FUN_005890b0 left it) till her level
// is empty: one player leaving the Frozen River while another stays must not
// clear it; the last one out does, by a warp, a respawn or leaving the game. No game data.
#include <character.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quests_act5.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string>

using namespace d2d::game;

// Two players in the Frozen River: the first out leaves frozen_kept, the last clears it.
int main() try {
    GameData data;
    Level river, town;
    river.id = d2d::rules::act5_detail::kFrozenRiver;
    town.id = d2d::rules::level_ids::kHarrogath;
    for (Level* level : { &river, &town }) level->ds1 = d2d::ds1::Map(8, 8, 1, 1);
    World world(&data, -1, -1);
    world.level = &river;
    Character partner;
    partner.name = "Partner";
    auto& stayer = world.join(partner, true);
    auto& leaver = *world.actor;
    world.split_levels = true;
    leaver.on_level = stayer.on_level = &river;
    world.act_as(leaver);

    world.frozen_kept = true;
    world.act5_enter(river, town);                 // the first leaves; theirs is still in the river
    assert(world.frozen_kept);
    leaver.on_level = &town;
    world.act_as(stayer);
    world.act5_enter(river, town);                 // the last one out
    assert(!world.frozen_kept);

    // The last one there respawns in town.
    data.town.id = town.id;
    data.town.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    world.frozen_kept = true;
    stayer.on_level = &river;
    world.act_as(stayer);
    world.respawn(1000);
    assert(stayer.on_level != &river && !world.frozen_kept);

    // The last one there leaves the game; with another still there her unit stays.
    world.frozen_kept = true;
    leaver.on_level = stayer.on_level = &river;
    auto& third = world.join(partner, true);
    third.on_level = &river;
    const std::string first_out = world.leave(third.id);
    assert(first_out == "no character store" && world.frozen_kept);
    leaver.on_level = &town;
    const std::string last_out = world.leave(stayer.id);
    assert(last_out == "no character store" && !world.frozen_kept);
    std::puts("OK: frozen_kept clears when the last player leaves the Frozen River");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_frozen_kept_last_leaver: %s\n", error.what());
    return 1;
}
