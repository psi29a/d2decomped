// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A quest's object (the last portals, the Ancients' farewell, Fana) is made as FUN_00555230 makes any
// object: its unit seed {a game seed step, 666} (FUN_00552df0), its init (FUN_0054f5d0) on the game's
// object seed; the fight's rng takes no part. Needs the game data; SKIPs without it.

#include <character.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quests_act5.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched || !loaded->builder) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    Character character;
    character.name = "Pilgrim";
    World world(&*loaded, -1, -1);
    world.enter(character);
    Level arreat = *loaded->level(d2d::rules::level_ids::kArreatSummit);
    world.level = &arreat;
    for (const int oid : { d2d::rules::RiteQuest::kFarewell, d2d::rules::EveQuest::kLastPortal, d2d::rules::PrisonQuest::kFana }) {
        const auto before = arreat.npcs.size();
        const auto fight_rng = world.fight.rng;
        auto expected = world.fight.spawning.game;
        const auto unit_seed = expected.next();
        world.make_quest_object(arreat, oid, 50, 50);
        assert(arreat.npcs.size() == before + 1);
        assert(arreat.npcs.back().seed.low == unit_seed && arreat.npcs.back().seed.high == 666);
        assert(world.fight.spawning.game.low == expected.low && world.fight.spawning.game.high == expected.high);
        assert(world.fight.rng.low == fight_rng.low && world.fight.rng.high == fight_rng.high);
    }
    std::puts("OK: a quest's object takes a game seed step as its unit seed, its init the object seed's (FUN_00555230)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_object_seed: %s\n", error.what());
    return 1;
}
