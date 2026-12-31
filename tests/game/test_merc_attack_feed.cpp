// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What Fight::merc_turn feeds the merc's attack think (FUN_005e5050 and its
// skill pick FUN_005e4d30): Inferno's distance is FUN_006416d0's (each axis
// less both half sizes), and a shooter's step aside is to a spot about its
// owner (FUN_005df530). No MPQs: d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <cues.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <monsters.hpp>
#include <npc.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <test_data.hpp>

#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kMercRow = 10, kFoeRow = 11, kInferno = 41, kMercX = 50, kMercY = 50;
constexpr std::uint32_t kNowMs = 40000;

// A subtile's centre in cells.
float centre(int sub) { return (float(sub) + 0.5f) / 5.f; }

struct Turn { int skill; bool walked; int goal_x, goal_y; };

// One think of an Iron Wolf (class 0x167, aip1 0) with Inferno at level 2, its
// foe `dx` subtiles east and its owner `owner_dy` south; both units size 2.
Turn turn(int dx, int owner_dy, std::uint32_t seed_low) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.monsters.types.resize(kFoeRow + 1);
    data.mon_npc.resize(kFoeRow + 1);
    fixture.mon_level(1, 100, 10, 10, 10);
    fixture.skill(kInferno, "Inferno");
    d2d::rules::Hireling hireling;
    hireling.version = 100;
    hireling.level = 1;
    hireling.default_chance = 10;
    hireling.skills[0] = { "Inferno", 7, 1000, 0, 2, 0 };
    data.rules.hirelings.push_back(hireling);
    for (const int row : { kMercRow, kFoeRow }) {
        auto& type = fixture.monster(row, row == kMercRow ? "act3hire" : "plain_mon", row);
        type.size = 2;
        type.can_walk = true;
        type.velocity = 6;
        type.threat = 10;
        data.mon_npc[std::size_t(row)].id = type.id;
        data.mon_npc[std::size_t(row)].hc_idx = row == kMercRow ? 0x167 : row;
        data.mon_npc[std::size_t(row)].size_x = data.mon_npc[std::size_t(row)].size_y = 2;
        data.mon_npc[std::size_t(row)].shape = UnitShape::monster(2, false, false, false);
    }

    Level level;
    level.id = 2;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 40, .height = 40 });
    const Level* level_ptr = &level;
    d2d::rules::Rng random{ 7 };
    Cues cues;
    cues.game_data = &data;
    Loot loot{ &data, level_ptr, random, cues };
    Fight fight{ &data, level_ptr, random, loot, cues };
    fight.mon_level = &level;

    Fight::Hero hero;
    hero.id = 1;
    hero.player.x = centre(kMercX);
    hero.player.y = centre(kMercY + owner_dy);
    hero.character.header.status = 0x20;                        // the expansion rows
    hero.character.header.merc_type = 0;
    hero.merc_npc = &data.mon_npc[kMercRow];
    hero.merc_st.level = 50;
    hero.merc_st.life = 500;
    hero.merc_ids = { kInferno, 0, 0, 0, 0, 0 };
    hero.merc_levels = { 2, 0, 0, 0, 0, 0 };                     // Inferno's reach: level / 2 + 4 = 5
    auto& merc = hero.merc.emplace();
    merc.type = kMercRow;
    merc.mode = "NU";
    merc.hit_points = 500;
    merc.unit.x = centre(kMercX);
    merc.unit.y = centre(kMercY);
    merc.unit.shape = data.mon_npc[kMercRow].shape;
    merc.seed.low = seed_low;
    merc.seed.high = 666;
    merc.next_act = kNowMs;
    fight.heroes = { &hero };
    fight.act_as(hero);

    Monster foe;
    foe.id = 2;
    foe.type = kFoeRow;
    foe.mode = "NU";
    foe.hit_points = 100;
    foe.stats.hit_points = 100;
    foe.killable = true;
    foe.unit.x = centre(kMercX + dx);
    foe.unit.y = centre(kMercY);
    foe.unit.shape = UnitShape::monster(2, false, false, false);
    fight.monsters.push_back(std::move(foe));

    const Crowd crowd;
    fight.merc_turn(kNowMs, 0.04f, crowd, false);
    const auto& after = *hero.merc;
    return { hero.merc_skill, after.mode == "WL", int(std::floor(after.unit.goal_x * 5)), int(std::floor(after.unit.goal_y * 5)) };
}

}  // namespace

// Inferno at both sides of its reach, and the step aside (FUN_005e5050, FUN_005e4d30).
int main() try {
    // 7 subtiles off, both size 2: FUN_006416d0 gives 5, inside Inferno's 5.
    int casts = 0;
    for (std::uint32_t seed = 1; seed <= 40; ++seed) casts += turn(7, 0, seed).skill == kInferno;
    assert(casts > 0);
    // 8 off it gives 6: never.
    for (std::uint32_t seed = 1; seed <= 40; ++seed) assert(turn(8, 0, seed).skill != kInferno);
    // A foe under 4 off: the step aside is 4 about the owner, 10 south.
    int about = 0;
    for (std::uint32_t seed = 1; seed <= 40; ++seed) {
        const Turn got = turn(2, 10, seed);
        about += got.walked && std::abs(got.goal_x - kMercX) <= 4 && std::abs(got.goal_y - (kMercY + 10)) <= 4;
    }
    assert(about > 0);
    std::printf("OK: Inferno from 7 off (%d of 40 thinks), %d steps about the owner\n", casts, about);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_attack_feed: %s\n", error.what());
    return 1;
}
