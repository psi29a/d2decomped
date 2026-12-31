// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An evil hut's first think with a target picks its class from the level's region on its unit seed (FUN_005e6020 from
// FUN_005e61b0), once: a think with none draws nothing, and the next with one keeps the class. The REAL
// monster_update on made-up rows: runs without the MPQs.
#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kLevelId = 2, kTiles = 40;
constexpr int kHutRow = 1, kFirstClass = 2, kClasses = 5;
constexpr int kHutX = 100, kHutY = 100;
constexpr int kFoeAway = 25;                             // past the 0x15 subtiles it lays within: it only stands

// The centre of a subtile, in cells.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

}  // namespace

// A think without a target, the first with one, then another.
int main() try {
    d2d::test::TestData fixture;
    fixture.mon_level(1, 100, 10, 10, 10);
    auto& hut_type = fixture.monster(kHutRow, "evilhut");
    hut_type.ai_name = "GenericSpawner";
    hut_type.size = 3;
    Level level;
    level.id = kLevelId;
    level.ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
    level.walk.assign(std::size_t(kTiles * 5 * kTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kTiles, .height = kTiles });
    Spawning spawning;
    spawning.regions.resize(std::size_t(kLevelId) + 1);
    auto& region = spawning.regions[std::size_t(kLevelId)];
    for (int row = kFirstClass; row < kFirstClass + kClasses; ++row) {
        fixture.monster(row, "class" + std::to_string(row)).generic_spawn = true;
        region.types.emplace_back(row, 1);
    }
    region.spawns = std::size_t(kClasses);
    const auto& data = fixture.data;

    d2d::rules::Rng seeds{ 3 }, game_rng{ 7 };
    std::vector<Monster> pack;
    pack.push_back(make_monster(data, kHutRow, centre(kHutX), centre(kHutY), seeds, 0));
    auto& hut = pack.front();
    hut.id = 1;
    hut.aware = hut.first_sight = true;
    std::array<Foe, 1> foes{};
    foes[0].x = centre(kHutX + kFoeAway);
    foes[0].y = centre(kHutY);
    foes[0].size = 2;
    foes[0].threat = 14;
    const Crowd crowd;
    std::vector<Missile> shots;
    std::uint32_t now = 40000;
    // One think; whether it drew on the hut's seed.
    const auto think = [&](bool target) {
        foes[0].alive = target;
        hut.mode = "NU";
        hut.next_act = now;
        const auto low = hut.seed.low, high = hut.seed.high;
        monster_update(data, level, hut, foes, game_rng, now, 0.04f, crowd, shots, pack, nullptr, nullptr, nullptr, nullptr, 0, &spawning);
        now += 40;
        return hut.seed.low != low || hut.seed.high != high;
    };

    const bool idle_drew = think(false);
    assert(!idle_drew && hut.ai_state3 == 0);
    auto expected_seed = hut.seed;
    const int expected = d2d::rules::spawner_class(data.monsters, region, expected_seed);
    assert(expected >= kFirstClass);
    const bool first_drew = think(true);
    assert(first_drew && hut.ai_state3 == expected + 2);                 // picked on the hut's own seed
    assert(hut.seed.low == expected_seed.low && hut.seed.high == expected_seed.high);
    const bool again_drew = think(true);
    assert(!again_drew && hut.ai_state3 == expected + 2);                // once
    std::puts("OK: a generic spawner's class");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_spawner_class: %s\n", error.what());
    return 1;
}
