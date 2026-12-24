// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Dragon Talon at a target already dead (FUN_005d5a30): its kicks don't ask whether the target lives, so the swings run
// out in the air, landing nothing; the last one still rolls its knockback on the kicker's seed.

#include "../test_data.hpp"

#include <ai/units.hpp>
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;
using d2d::rules::ServerStartFunction;

int main() try {
    constexpr int kTalon = 1;
    d2d::test::TestData made;
    made.monster(0, "fallen");
    made.skill(0, "Attack").srvdofunc = ServerDoFunction::kAttack;
    auto& talon = made.skill(kTalon, "Dragon Talon");
    talon.srvstfunc = ServerStartFunction::kDragonTalon;
    talon.srvdofunc = ServerDoFunction::kDragonTalon;
    talon.anim = "KK";
    Level field;
    field.id = d2d::rules::level_ids::kBloodMoor;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(80 * 80, 0);
    World world(&made.data, 5, 5);
    world.level = &field;
    auto& fight = world.fight;
    fight.enter(&field);
    fight.skill_level = [](int) { return 1; };
    fight.monsters.clear();
    auto& monster = fight.monsters.emplace_back();
    monster.type = 0; monster.id = 90;
    monster.unit.x = 4.5f; monster.unit.y = 4.1f;
    monster.hit_points = 0;                                  // killed by the kick before
    auto& kicker = *world.actor;
    kicker.player.x = kicker.player.y = 4.1f;
    kicker.character.stats.values[d2d::d2s::kLife] = 100 << 8;
    kicker.swing_skill = kTalon;
    kicker.attack_mon = kicker.attack_player = -1;
    kicker.talon_column = 0;
    kicker.kicks_left = 3;
    kicker.seed = d2d::rules::Rng{ 5 };
    const auto unmoved = [](const d2d::rules::Rng& left, const d2d::rules::Rng& right) { return left.low == right.low && left.high == right.high; };
    const auto before = kicker.seed;

    for (const int left : { 2, 1 }) {
        kicker.pstruck = true;
        fight.talon_kicks(1000);
        assert(kicker.kicks_left == left && !kicker.pstruck);        // another swing in the air
        assert(unmoved(kicker.seed, before));
    }
    kicker.pstruck = true;
    fight.talon_kicks(2000);
    assert(kicker.kicks_left == 0 && kicker.pstruck);
    auto rolled = before;
    static_cast<void>(d2d::rules::knockback_roll(100, rolled));
    assert(unmoved(kicker.seed, rolled) && !unmoved(rolled, before));

    kicker.kicks_left = 3;
    kicker.pmode = kModeDT;
    fight.talon_kicks(3000);
    assert(kicker.kicks_left == 0);                                  // the kicker dead: over
    std::puts("OK: Dragon Talon kicks on at a dead target");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_talon_dead_target: %s\n", error.what());
    return 1;
}
