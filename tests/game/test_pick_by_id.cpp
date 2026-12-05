// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_0056bd10's pick (callback 0x56bcd0) goes by unit id (+0xc, unsigned): the lowest id above the last one's, else
// the lowest, whatever order d2d keeps its monsters in (Fight::pick_after). With made-up data: three monsters kept as
// ids 0x10, 0x30, 0x20, and Zeal's next target (Fight::other_target, do 13: FUN_005dbc60 hands it the last target's id).

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

Monster make_foe(int id, float pos_x, float pos_y) {
    Monster monster;
    monster.type = 1;
    monster.id = id;
    monster.mode = "NU";
    monster.stats.level = 1;
    monster.stats.hit_points = 100;
    monster.set_life_fine(100 << 8);
    monster.unit.x = pos_x;
    monster.unit.y = pos_y;
    monster.npc.size_x = 1;
    monster.npc.size_y = 1;
    return monster;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    test.monster(1, "fallen1").size = 1;

    Level open;
    open.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    open.walk.assign(80 * 80, 0);
    Character character;
    character.character_class = d2d::d2s::kPaladin;
    character.name = "Paladin";
    character.stats.values[d2d::d2s::kLevel] = 10;
    World world(&test.data, -1, -1);
    world.enter(character);
    world.level = &open;
    auto& fight = world.fight;
    auto& actor = *world.actor;
    fight.enter(&open);

    actor.player.x = 10.f;
    actor.player.y = 10.f;
    fight.monsters = { make_foe(0x10, 10.4f, 10.f), make_foe(0x30, 10.f, 10.4f), make_foe(0x20, 9.6f, 10.f) };
    constexpr std::array<int, 3> kAll{ 0, 1, 2 };
    assert(fight.pick_after(kAll, 0) == 2);                          // after 0x10: 0x20, kept last
    assert(fight.pick_after(kAll, 2) == 1);                          // after 0x20: 0x30
    assert(fight.pick_after(kAll, 1) == 0);                          // after 0x30: round to the lowest, 0x10
    assert(fight.pick_after(kAll, -1) == 0);
    assert(fight.pick_after({}, 0) == -1);
    std::puts("OK: FUN_0056bd10's pick goes by unit id, not by where the monster is kept");

    const auto reach = fight.in_reach();
    assert(reach.size() == 3);
    actor.attack_mon = 0;
    fight.other_target();
    assert(actor.attack_mon == 2);
    std::puts("OK: Zeal's next target after 0x10 is 0x20");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pick_by_id: %s\n", error.what());
    return 1;
}
