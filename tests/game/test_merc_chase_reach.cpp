// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A melee mercenary's run at its foe ends when it is in reach by the attack think's own tests: FUN_005e5050 runs
// it at the foe (FUN_005ded00) while merc_gap is over 2 or FUN_00622c40 says it isn't in melee. A foe 5 x 3
// subtiles off is within 1.1 cells and not in melee: the run must go on until the mercenary swings (issue #1424,
// it stood there, setting off and stopping each frame). The REAL Fight::merc_turn, a frame at a time, on an open
// level with made-up rows: runs without the MPQs.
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
#include <world.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kMercRow = 10, kFoeRow = 11;
constexpr int kMercX = 50, kMercY = 50;
constexpr int kAcross = -5, kDown = -3;               // the foe from the mercenary, in subtiles

// The centre of a subtile, in cells.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

// An Act 2 hireling's row and a plain foe's, both two subtiles wide.
d2d::test::TestData rows() {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    fixture.mon_level(1, 100, 10, 10, 10);
    d2d::rules::Hireling hireling;
    hireling.version = 100;
    hireling.level = 1;
    hireling.default_chance = 100;
    data.rules.hirelings.push_back(hireling);
    for (const auto& [row, name] : { std::pair{ kMercRow, "act2hire" }, std::pair{ kFoeRow, "foe" } }) {
        auto& type = fixture.monster(row, name);
        type.size = 2;
        type.melee_rng = 1;
        type.can_walk = true;
        type.velocity = 6;
        type.threat = 10;
        type.diff[0].aip = { row == kMercRow ? 100 : 0, 0, 0, 0, 0, 0, 0, 0 };
        auto& npc = data.mon_npc[std::size_t(row)];
        npc.id = name;
        npc.hc_idx = row == kMercRow ? 0x152 : row;
        npc.size_x = npc.size_y = 2;
        npc.shape = UnitShape::monster(2, false, false, false);
    }
    return fixture;
}

}  // namespace

// A foe near in cells but out of melee (FUN_00622c40): the mercenary runs on and swings (FUN_005e5050).
int main() try {
    const d2d::test::TestData fixture = rows();
    const auto& data = fixture.data;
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
    hero.player.y = centre(kMercY + 6);
    hero.character.header.status = 0x20;                        // the expansion rows
    hero.merc_npc = &data.mon_npc[kMercRow];
    hero.merc_st.level = 50;
    hero.merc_st.life = 500;
    auto& merc = hero.merc.emplace();
    merc.type = kMercRow;
    merc.mode = "NU";
    merc.hit_points = 500;
    merc.unit.x = centre(kMercX);
    merc.unit.y = centre(kMercY);
    merc.unit.shape = data.mon_npc[kMercRow].shape;
    fight.heroes = { &hero };
    fight.act_as(hero);

    auto& foe = fight.monsters.emplace_back();
    foe.id = 2;
    foe.type = kFoeRow;
    foe.mode = "NU";
    foe.hit_points = foe.stats.hit_points = 1000000;
    foe.killable = true;
    foe.unit.x = centre(kMercX + kAcross);
    foe.unit.y = centre(kMercY + kDown);
    foe.unit.shape = data.mon_npc[kFoeRow].shape;

    const Crowd crowd;
    bool ran = false, swung = false;
    for (std::uint32_t now = 1000 * kTickMs; now < 1200 * kTickMs && !swung; now += kTickMs) {
        fight.merc_turn(now, 0.04f, crowd, false);
        ran = ran || merc.mode == "RN";
        swung = merc.mode == "A1";
    }
    if (!ran || !swung) {
        std::printf("FAIL: the mercenary %s and %s; mode %s, %.2f x %.2f cells from its foe\n", ran ? "ran" : "never ran",
                    swung ? "swung" : "never swung", std::string(merc.mode).c_str(), double(float(merc.unit.x) - float(foe.unit.x)),
                    double(float(merc.unit.y) - float(foe.unit.y)));
        return 1;
    }
    std::puts("OK: a mercenary runs at its foe until it is in melee (FUN_005e5050, FUN_00622c40)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_chase_reach: %s\n", error.what());
    return 1;
}
