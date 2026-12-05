// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Charge's run cut short out of reach (FUN_005cf900 0x5cfa01..0x5cfac3), with made-up data: FUN_0056bd10 (flags 3,
// radius 3) walks whole subtiles through FUN_0056b7e0 (Fight::foes_within, area_reach); a pick FUN_00622c40 has in
// reach becomes the target and the run stops for the attack frames (FUN_00571b70 at 0x5cfa0e); none ends the skill.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <sequences.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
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
    monster.stats.hit_points = 100;
    monster.set_life_fine(100 << 8);
    monster.unit.x = pos_x;
    monster.unit.y = pos_y;
    monster.npc.size_x = 1;
    monster.npc.size_y = 1;
    return monster;
}

// A run of 8 frames, then 7 of the attack (an event on the fourth), as Charge's.
constexpr std::array<d2d::rules::SeqFrame, 15> kChargeSeq = {
    d2d::rules::SeqFrame{ kModeRN, 0, 0 }, d2d::rules::SeqFrame{ kModeRN, 1, 0 }, d2d::rules::SeqFrame{ kModeRN, 2, 0 },
    d2d::rules::SeqFrame{ kModeRN, 3, 0 }, d2d::rules::SeqFrame{ kModeRN, 4, 0 }, d2d::rules::SeqFrame{ kModeRN, 5, 0 },
    d2d::rules::SeqFrame{ kModeRN, 6, 0 }, d2d::rules::SeqFrame{ kModeRN, 7, 0 }, d2d::rules::SeqFrame{ 7, 0, 0 },
    d2d::rules::SeqFrame{ 7, 1, 0 },       d2d::rules::SeqFrame{ 7, 2, 0 },       d2d::rules::SeqFrame{ 7, 3, 1 },
    d2d::rules::SeqFrame{ 7, 4, 0 },       d2d::rules::SeqFrame{ 7, 5, 0 },       d2d::rules::SeqFrame{ 7, 6, 0 },
};

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    auto& row = test.monster(1, "fallen1");
    row.is_att = true;
    row.size = 1;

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

    // The walk is whole subtiles: (10.10, 10.01) is subtile (50, 50), (10.10, 10.79) is (50, 53), 3 off though 3.9
    // subtiles apart; (10.10, 10.80) is (50, 54), out.
    actor.player.x = 10.10f;
    actor.player.y = 10.01f;
    fight.monsters = { make_foe(0x7001, 10.10f, 10.79f), make_foe(0x7002, 10.10f, 10.80f) };
    const auto within = fight.foes_within(3);
    assert(within.size() == 1 && within[0] == 0);
    assert(fight.foes_within(0).empty());
    std::puts("OK: FUN_0056bd10's walk for Charge and Strafe is whole subtiles");

    // A pick in reach: it becomes the target and the run stops, on to the attack frames.
    constexpr std::uint32_t kNow = 10000;
    const auto run = [&](float foe_x) {
        actor.player.x = 10.f;
        actor.player.y = 10.f;
        fight.monsters = { make_foe(0x7001, 20.f, 20.f), make_foe(0x7002, foe_x, 10.f) };
        actor.attack_mon = 0;
        actor.seq = kChargeSeq;
        actor.seq_frame_ms = 40;
        actor.player.mode_ms = kNow - 3 * 40;
        actor.seq_loop = true;
        actor.smove = { 20.f, 20.f, 5.f, true, false };
        actor.pmode_until = ~0u;
        fight.charge_run_ended(kNow);
    };
    run(10.6f);
    assert(fight.melee_reach_to(fight.monsters[1], false, false));
    assert(actor.attack_mon == 1 && !actor.smove.active && !actor.seq_loop);
    assert(fight.seq_at(kNow) == fight.charge_run_frames() && actor.pmode_until == kNow + 7 * 40);
    std::puts("OK: a Charge cut short takes the next unit in reach and stops for its attack");

    // None in reach: the skill ends.
    run(10.6f + 0.2f * 2);
    assert(!fight.melee_reach_to(fight.monsters[1], false, false));
    assert(actor.attack_mon == 0 && !actor.smove.active && !actor.seq_loop && actor.pmode_until == kNow);
    std::puts("OK: a Charge cut short with none in reach ends");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_run_end: %s\n", error.what());
    return 1;
}
