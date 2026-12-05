// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Charge's path (FUN_005cf6b0) keeps the player's mask, 0x1c09 with the units' 0x1000: it calls no FUN_00648ce0, as
// Whirlwind's start does. So a monster standing on the line to the target is gone round, never run through, and the
// run still reaches its target. Made-up data on an open grid: no game files needed.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <sequences.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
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
    monster.stats.hit_points = 100000;
    monster.set_life_fine(100000 << 8);
    monster.stun_until = ~0u;                                      // they stand
    monster.unit.x = pos_x;
    monster.unit.y = pos_y;
    monster.npc.size_x = 1;
    monster.npc.size_y = 1;
    monster.unit.shape = UnitShape::monster(1, false, false, false);   // a size-1 walker's (MonStats SizeX 1)
    return monster;
}

// Charge's sequence 4: 8 run frames, then 7 of the attack.
constexpr std::array<d2d::rules::SeqFrame, 15> kChargeSeq = {
    d2d::rules::SeqFrame{ kModeRN, 0, 1 }, d2d::rules::SeqFrame{ kModeRN, 1, 1 }, d2d::rules::SeqFrame{ kModeRN, 2, 1 },
    d2d::rules::SeqFrame{ kModeRN, 3, 1 }, d2d::rules::SeqFrame{ kModeRN, 4, 1 }, d2d::rules::SeqFrame{ kModeRN, 5, 1 },
    d2d::rules::SeqFrame{ kModeRN, 6, 1 }, d2d::rules::SeqFrame{ kModeRN, 7, 1 }, d2d::rules::SeqFrame{ 7, 1, 0 },
    d2d::rules::SeqFrame{ 7, 4, 0 },       d2d::rules::SeqFrame{ 7, 5, 3 },       d2d::rules::SeqFrame{ 7, 6, 1 },
    d2d::rules::SeqFrame{ 7, 8, 0 },       d2d::rules::SeqFrame{ 7, 10, 0 },      d2d::rules::SeqFrame{ 7, 12, 0 },
};

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    auto& row = test.monster(1, "fallen1");
    row.is_att = true;
    row.size = 1;
    auto& charge = test.skill(107, "Charge");
    charge.srvstfunc = d2d::rules::ServerStartFunction::kCharge;
    charge.srvdofunc = d2d::rules::ServerDoFunction::kCharge;
    charge.par[0] = 150;                                            // made up: a run at 2x the run velocity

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

    actor.player.x = 4.1f;
    actor.player.y = 8.1f;
    const float line_y = actor.player.y;
    fight.monsters = { make_foe(0x7001, actor.player.x + 4.f, line_y), make_foe(0x7002, actor.player.x + 2.f, line_y) };
    actor.attack_mon = 0;
    actor.attack_player = -1;
    actor.swing_skill = charge.id;
    actor.move_x = fight.monsters[0].unit.x;
    actor.move_y = fight.monsters[0].unit.y;
    actor.seq = kChargeSeq;
    actor.seq_frame_ms = 40;
    constexpr std::uint32_t kStart = 10000;
    actor.player.mode_ms = kStart;
    fight.start_move(charge, kStart);
    assert(actor.smove.active && actor.seq_loop && !actor.smove.route.empty());

    bool through = false, stopped = false;
    float off_line = 0;
    for (std::uint32_t now = kStart + 40; now < kStart + 400 * 40 && !stopped; now += 40) {
        fight.skill_step(now, 0.04f);
        while (actor.charge_next_do != 0 && now >= actor.charge_next_do) fight.charge_do(actor.charge_next_do, false);
        stopped = !actor.smove.active;
        Crowd in_way;
        in_way.units.push_back(&fight.monsters[1].unit);
        through = through || in_way.at(actor.player.x, actor.player.y, &actor.player);
        off_line = std::max(off_line, std::abs(actor.player.y - line_y));
    }
    assert(stopped && !through && off_line > 0.15f && fight.melee_reach_to(fight.monsters[0], false, false));
    std::printf("OK: Charge goes round a monster in its line (%.1f cells off it) and reaches its target\n", double(off_line));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_around: %s\n", error.what());
    return 1;
}
