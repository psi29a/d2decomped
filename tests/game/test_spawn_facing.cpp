// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A made monster faces 0 (path +0x64 / +0x65 0 / 0) and draws nothing for it: FUN_00649d00 makes the path
// zeroed and FUN_005735a0's first mode request has no direction (FUN_005a7e60). tools/emu/spawn_facing.py
// reads every monster game.exe's room population makes (seeds 1..6, levels 2, 3, 8, 17, 41, 79, 107): all 0 / 0.
// A morph (FUN_00574370) re-inits the same unit (FUN_00574250), its path and facing kept.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    constexpr int kSkeletonRow = 0x11, kZombieRow = 0x12;
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    fixture.monster(kSkeletonRow, "skeleton1");
    fixture.monster(kZombieRow, "zombie1");
    fixture.mon_level(1, 100, 10, 10, 10);

    for (std::uint32_t seed = 1; seed <= 64; ++seed) {
        d2d::rules::Rng game_rng{ seed };
        const auto kept = game_rng;
        auto made = make_monster(data, kSkeletonRow, 4.1f, 4.1f, game_rng, 0, true, 1, -1, d2d::rules::Rng{ seed * 7 });
        assert(made.unit.facing.now == 0 && made.unit.facing.goal == 0);
        assert(made.unit.dir == kDir16FromSector[0]);
        assert(made.unit.wait_until == 0);
        assert(game_rng.low == kept.low && game_rng.high == kept.high);   // its own seed given: no draw on the game's

        face(made.unit, kDir16FromSector[5]);
        const auto facing = made.unit.facing;
        morph_monster(data, made, kZombieRow, game_rng, 1);
        assert(made.unit.facing.now == facing.now && made.unit.facing.goal == facing.goal && made.unit.dir == kDir16FromSector[5]);
    }
    std::puts("OK: a made monster faces 0 with no draw (FUN_00649d00, FUN_005a7e60); a morph keeps its facing");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_spawn_facing: %s\n", error.what());
    return 1;
}
