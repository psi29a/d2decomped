// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A chest trap's monster is made by FUN_00582420, gets its first think two
// frames later through FUN_00573780, and FUN_005fb5b0 fires only when
// FUN_005dd7f0 found a target within aip1 (25 subtiles for Trap-Missile). The monster's unit seed is a game
// seed step, and its shots' to-hit rolls on it.

#include <character.hpp>
#include <character_store.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) {
        std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str());
        return D2D_TEST_SKIPPED;
    }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) {
        std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n");
        return D2D_TEST_SKIPPED;
    }
    Level& moor = const_cast<Level&>(*data->level(d2d::rules::level_ids::kBloodMoor));
    d2d::rules::Rng made_rng{ 7 };
    auto made_character = new_character(*data, 2, "Headless", false, true, made_rng);
    Character character;
    character.character_class = 2;
    character.name = "Headless";
    character.header = made_character.header;
    character.stats = made_character.stats;
    character.items = made_character.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    // A chest in a room of the moor as built, the player 5 cells east: its room comes into play as the player stands
    // there (FUN_00582420's spot draws are its room's seed).
    float trap_x = -1, trap_y = -1;
    for (float y = 4.f; y < float(moor.ds1.height()) - 4.f && trap_x < 0; y += 1.f)
        for (float x = 4.f; x < float(moor.ds1.width()) - 8.f && trap_x < 0; x += 1.f)
            if (room_of(moor, x, y) >= 0 && room_of(moor, x + 5.2f, y) >= 0) { trap_x = x + 0.1f; trap_y = y + 0.1f; }
    assert(trap_x > 0);
    world.level = &moor;
    world.fight.enter(&moor);
    world.actor->player.x = trap_x + 5.f;                 // exactly 25 subtiles
    world.actor->player.y = trap_y;
    std::uint32_t made_at = 1000 * kTickMs;
    world.tick({}, made_at, made_at - kTickMs);
    world.fight.missiles.clear();
    const auto game_before = world.fight.spawning.game;
    world.spring_trap(2, trap_x, trap_y, 8, made_at);
    assert(world.fight.missiles.empty());                 // the old port fired here
    assert(world.fight.spawning.game.low != game_before.low);   // its monster's unit seed: a game seed step (FUN_00552df0)
    world.spring_traps(made_at + 2 * kTickMs - 1);
    assert(world.fight.missiles.empty());
    world.spring_traps(made_at + 2 * kTickMs);
    assert(world.fight.missiles.size() == 1);
    assert(world.fight.missiles.back().aim_at);
    assert(std::abs(world.fight.missiles.back().aim_at->first - float(world.actor->player.x)) < 0.001f);
    assert(world.fight.missiles.back().owner_unit_seed);  // its to-hit on the trap monster's seed (FUN_0057d9b0)

    world.fight.missiles.clear();
    world.actor->player.x = trap_x + 5.2f;                // 26 subtiles: searched, outside aip1
    world.spring_trap(2, trap_x, trap_y, 8, made_at + 1000);
    world.spring_traps(made_at + 1000 + 2 * kTickMs);
    assert(world.fight.missiles.empty());
    std::puts("OK: Trap-Missile waits two frames and fires only through aip1");

    // Its room not in play: FUN_005b3090 places nothing, FUN_0064e840 finds a box beside it, and FUN_005b2f20
    // (0x582475) places nothing in that room either: no monster, no game seed step.
    auto& rooms_up = world.fight.spawning.levels[&moor].rooms_up;
    const auto chest_room = std::size_t(room_of(moor, trap_x, trap_y));
    assert(chest_room < rooms_up.size());
    rooms_up[chest_room] = false;
    const auto seed_before = world.fight.spawning.game;
    world.spring_trap(2, trap_x, trap_y, 8, made_at + 2000);
    assert(world.fight.spawning.game.low == seed_before.low);
    std::puts("OK: a trap in a room not in play makes no monster round its fallback spot");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_chest_trap_think: %s\n", error.what());
    return 1;
}
