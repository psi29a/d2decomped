// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// a2q4's palace objects make their NPCs as Lut Gholein's rooms come up (InitFn 19, FUN_0059f440): the gate guard
// (331) a subtile east of object 122, tried on the room's seed (FUN_005b3090 -> FUN_005b2a00, radius -1: three
// steps) and made as a unit (a game seed step, its look's draws). With quest 14's bit 13 set no guard is made:
// the room's seed stands three steps short and the game seed elsewhere. Needs the 1.14d MPQs.

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <spawning.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <stdexcept>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

struct After { d2d::rules::Rng room, game, guard; };

// The rooms round object 122 brought up with the Seven Tombs open (state 0), `guard_gone`: quest 14 bit 13.
After bring_up(const GameData& data, const Level& town, int x, int y, bool guard_gone) {
    auto spawning = start_spawning(data, 0);
    spawning.tombs_open = true;
    spawning.tombs_state = 0;
    if (guard_gone) d2d::rules::quest::set(spawning.game_quests, 14, 13);
    static_cast<void>(player_moved(data, spawning, town, (float(x) + 0.5f) / 5, (float(y) + 0.5f) / 5, true));
    const int room = room_of(town, (float(x + 1) + 0.5f) / 5, (float(y) + 0.5f) / 5);
    const auto& state = spawning.levels[&town];
    if (room < 0 || std::size_t(room) >= state.room_seeds.size() || std::size_t(room) >= state.rooms_up.size() || !state.rooms_up[std::size_t(room)])
        throw std::runtime_error("the guard's room didn't come up");
    After after{ state.room_seeds[std::size_t(room)], spawning.game, {} };
    for (const auto& npc : town.npcs) if (npc.palace == 4) after.guard = npc.seed;
    return after;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    const auto* town = data.level(d2d::rules::level_ids::kLutGholein);
    if (!town) throw std::runtime_error("no Lut Gholein");
    int object_x = -1, object_y = -1;
    for (const auto& unit : town->units)
        if (unit.type == d2d::rules::unit_type::kObject && unit.id == 122) { object_x = unit.x; object_y = unit.y; }
    if (object_x < 0) throw std::runtime_error("no object 122");

    const After gone = bring_up(data, *town, object_x, object_y, true);
    const After made = bring_up(data, *town, object_x, object_y, false);
    auto stepped = gone.room;
    for (int step = 0; step < 3; ++step) stepped.next();
    std::printf("the guard's room seed %08x:%08x made, %08x:%08x without; the game seed %08x / %08x\n", made.room.low, made.room.high, gone.room.low, gone.room.high,
                made.game.low, gone.game.low);
    assert(made.room.low == stepped.low && made.room.high == stepped.high);   // FUN_005b2a00's three steps, radius -1
    assert(made.game.low != gone.game.low);                                  // the unit made off the game seed
    assert(made.guard.low != gone.guard.low || made.guard.high != gone.guard.high);
    std::puts("OK: the palace guard is made as his room comes up, on its seed and the game's (FUN_0059f440)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_palace_makes: %s\n", error.what());
    return 1;
}
