// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// MonStats deathDmg at a death's start (FUN_005a6ff0): an Undead Stygian Doll's blast (its row's most life by
// MonsterCEDamagePercent, 60 % of it up to it, half a point each) on the players within 5 subtiles; a siege beast's
// imp off by its Imp Teleport, or dead with it when it isn't evil; any other's 32nd of the life of a player by it in
// its room. The bin ids are game.exe's, the rows made up (test_data.hpp).

#include <ai.hpp>
#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kDoll = 0xd4, kBeast = 0x1b9, kImp = 0x1ec, kWindow = 5, kTeleport = 3;
constexpr std::uint32_t kNow = 4000;

Monster unit_of(int type, int unit_id, float x) {
    Monster unit;
    unit.type = type; unit.id = unit_id;
    unit.unit.x = x; unit.unit.y = 8.1f;
    unit.hit_points = unit.stats.hit_points = 100;
    unit.stats.level = 1;
    return unit;
}

}  // namespace

int main() try {
    assert(d2d::rules::doll_blast(1000, 0) == std::pair(300, 500) && d2d::rules::doll_blast(1000, 1) == std::pair(210, 350)
           && d2d::rules::doll_blast(1000, 2) == std::pair(120, 200));

    d2d::test::TestData test;
    test.monster(kImp, "imp1").skill[0] = "Imp Teleport";
    test.data.monsters.types[kImp].sk_mode[0] = "S1";
    test.skill(kTeleport, "Imp Teleport");
    for (const int row : { kDoll, kBeast, kWindow }) {
        auto& type = test.monster(row, row == kDoll ? "bonefetish1" : row == kBeast ? "siegebeast1" : "window1");
        type.death_dmg = true;
        for (auto& per_difficulty : type.diff) per_difficulty.max_hp = 100;
    }
    test.data.mon_bin.resize(kImp + 1);
    for (std::size_t row = 0; row < test.data.mon_bin.size(); ++row) test.data.mon_bin[row] = row;
    test.mon_level(0, 1, 1, 1, 1);
    test.mon_level(1, 1000, 1, 1, 1);
    Level den;
    den.id = 2;
    den.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    den.walk.assign(6400, 0);
    den.rooms.push_back({ .x = 0, .y = 0, .width = 16, .height = 16 });

    const auto dies = [&](int type, float player_x) {
        World world(&test.data, -1, -1);
        world.level = &den;
        auto& fight = world.fight;
        fight.enter(&den);
        fight.mon_level = &den;
        world.actor->character.stats.values[d2d::d2s::kLife] = 3200 << 8;
        fight.monsters.clear();
        fight.monsters.push_back(unit_of(type, 60, 8.1f));
        std::array<Foe, 2> foes;
        foes[0].id = -2 - 2 * world.actor->id;
        foes[1].id = 700; foes[1].pet = true;
        for (auto& foe : foes) { foe.x = player_x; foe.y = 8.1f; }
        set_mode(test.data, fight.monsters[0], "DT", kNow);
        fight.boss_events(foes, kNow);
        fight.boss_events(foes, kNow + 40);
        assert(foes[1].damage == 0 && foes[1].blows.empty());                      // players alone
        return std::pair{ foes[0].damage, foes[0].blows.size() };
    };
    const auto [blast, blasts] = dies(kDoll, 9.1f);
    assert(blasts == 1 && blast >= 150 && blast <= 250);                             // half of 300..500
    assert(dies(kDoll, 9.3f).second == 0);                                           // 6 subtiles off
    assert(dies(kWindow, 8.5f) == (std::pair<int, std::size_t>{ 100, 1 }));          // 3200 >> 5
    assert(dies(kWindow, 9.7f).second == 0);
    std::puts("OK: a doll's blast, a window's splinters");

    for (const bool evil : { true, false }) {
        World world(&test.data, -1, -1);
        world.level = &den;
        auto& fight = world.fight;
        fight.enter(&den);
        fight.mon_level = &den;
        fight.monsters.clear();
        fight.monsters.push_back(unit_of(kBeast, 60, 8.1f));
        fight.monsters.push_back(unit_of(kImp, 61, 8.1f));
        fight.monsters[0].bound = 1;
        fight.monsters[1].bound = 0; fight.monsters[1].riding = true; fight.monsters[1].align = evil ? 0 : 2;
        set_mode(test.data, fight.monsters[0], "DT", kNow);
        fight.boss_events({}, kNow);
        const auto& imp = fight.monsters[1];
        assert(imp.mode == (evil ? "S1" : "DT") && imp.alive() == evil && (!evil || (imp.skill == kTeleport && imp.skill_unit < 0)));
    }
    std::puts("OK: a siege beast's rider gets off, or dies with it");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_death_damage: %s\n", error.what());
    return 1;
}
