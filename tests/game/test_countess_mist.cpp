// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Countess's death (the questcomplete hook 0x4ad2f0's case 0x2d, FUN_0046b710): a towermist and a
// towerchestspawner at her treasure chest (object 371) in her room, else 15 subtiles up and left of her.
// Their client functions, from made-up rows: do 25 (FUN_004d4dc0) lays CltSubMissile1 every CltParam3'th frame
// from within CltParam2 subtiles, aimed within CltParam1; do 30 (FUN_004d5470) from its CltParam1'th frame,
// every CltParam2'th, from its own subtile, aimed within CltParam3. No game data.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missile_flight.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <span>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kCountessClass = 0x2d;

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }
int subtile(float cells) { return int(std::floor(cells * 5)); }

}  // namespace

int main() try {
    GameData data;
    data.mon_bin.assign(kCountessClass + 1, 0);
    data.mon_bin[kCountessClass] = 7;
    auto& trail = data.missiles["towermisttrail"];
    trail.name = "towermisttrail"; trail.range = 20;
    auto& mist = data.missiles["towermist"];
    mist.name = "towermist"; mist.clt_do = 25; mist.range = 400; mist.clt_params = { 10, 3, 1, 0, 0 }; mist.clt_sub_info = &trail;
    auto& spawner = data.missiles["towerchestspawner"];
    spawner.name = "towerchestspawner"; spawner.clt_do = 30; spawner.range = 400; spawner.clt_params = { 150, 2, 5, 0, 0 }; spawner.clt_sub_info = &trail;
    Level cellar;
    cellar.ds1 = d2d::ds1::Map(24, 24, 1, 1);
    cellar.walk.assign(120 * 120, 0);
    cellar.rooms.push_back({ .x = 0, .y = 0, .width = 8, .height = 8 });
    cellar.rooms.push_back({ .x = 8, .y = 0, .width = 8, .height = 8 });
    Npc chest;
    chest.root = "objects";
    chest.object_id = d2d::rules::object_ids::kLargeChestR;
    chest.x = centre(12); chest.y = centre(30);
    cellar.npcs.push_back(chest);
    World world(&data, -1, -1);
    world.level = &cellar;
    auto& fight = world.fight;
    Monster countess;
    countess.type = 7;
    countess.id = 40;
    countess.unit.x = centre(25); countess.unit.y = centre(25);
    const auto laid_at = [&] {
        std::vector<std::pair<int, int>> spots;
        for (const auto& missile : fight.missiles) {
            assert(missile.visual_only && missile.owner == countess.id);
            spots.emplace_back(subtile(missile.x), subtile(missile.y));
        }
        return spots;
    };
    fight.quest_death(countess, 0);
    assert(fight.missiles.size() == 2 && fight.missiles[0].info == &mist && fight.missiles[1].info == &spawner);
    assert(std::ranges::all_of(laid_at(), [](const auto& spot) { return spot == std::pair{ 12, 30 }; }));   // her room's chest
    fight.missiles.clear();
    cellar.npcs.front().x = centre(50);                                       // the chest in the next room: not hers
    fight.quest_death(countess, 0);
    assert(std::ranges::all_of(laid_at(), [](const auto& spot) { return spot == std::pair{ 10, 10 }; }));   // 15 up and left
    std::puts("OK: the Countess's mist at her room's chest, else 15 subtiles off her (FUN_0046b710)");

    // Each alone: the trails it lays, by age, with their start and aim off its subtile.
    struct Laid { int age = 0, from_x = 0, from_y = 0, aim_x = 0, aim_y = 0; };
    const auto run = [&](const GameData::MissileInfo& row) {
        std::vector<Missile> missiles;
        missiles.push_back(Missile{ &row, centre(10), centre(10), 0, 0, 0, 0, std::uint32_t(row.range) * 40, {} });
        missiles.back().visual_only = true;
        d2d::rules::Rng rng{ 7 };
        std::array<Foe, 1> nobody{};
        std::vector<Laid> laid;
        for (std::uint32_t now = 0; now < std::uint32_t(row.range) * 40; now += 40) {
            missiles_update(cellar, missiles, std::span<Foe>(nobody.data(), 0), rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                            [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
            for (const auto& made : missiles)
                if (made.info == &trail && made.born == now && made.aim_at)
                    laid.push_back({ int(now / 40), subtile(made.x) - 10, subtile(made.y) - 10,
                                     subtile(made.aim_at->first) - subtile(made.x), subtile(made.aim_at->second) - subtile(made.y) });
        }
        return laid;
    };
    const auto from_mist = run(mist);
    assert(from_mist.size() >= 390);                                          // CltParam3 1: one a frame
    for (const auto& one : from_mist) assert(std::abs(one.from_x) <= 3 && std::abs(one.from_y) <= 3 && std::abs(one.aim_x) <= 10 && std::abs(one.aim_y) <= 10);
    const auto from_spawner = run(spawner);
    assert(!from_spawner.empty() && from_spawner.front().age == 150);
    for (const auto& one : from_spawner) assert(one.age % 2 == 0 && one.from_x == 0 && one.from_y == 0 && std::abs(one.aim_x) <= 5 && std::abs(one.aim_y) <= 5);
    assert(from_spawner.size() == std::size_t((400 - 150) / 2));
    std::printf("OK: %zu mist trails; %zu from the spawner, from frame 150 every 2nd\n", from_mist.size(), from_spawner.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_countess_mist: %s\n", error.what());
    return 1;
}
