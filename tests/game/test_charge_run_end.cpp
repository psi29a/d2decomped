// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Charge's do (FUN_005cf900, Fight::charge_do) with made-up data. FUN_0056bd10 (flags 3, radius 3) walks whole
// subtiles through FUN_0056b7e0 (Fight::foes_within, area_reach). Its path ended out of reach (0x5cfa01..0x5cfac3):
// a pick FUN_00622c40 has in reach becomes the target and the run stops, but no do is left to strike it, so the
// sequence plays on to its end (bugs.md #150); none ends the skill a frame on. The run: a do a frame, row 0 again
// after 7 (0x5cface). In reach: row 8, then a frame on the attack's do strikes and plays from row 7 (0x5cfb2f).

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

    constexpr std::uint32_t kNow = 10000;
    const auto run = [&](float foe_x, float target_x) {
        actor.player.x = 10.f;
        actor.player.y = 10.f;
        fight.monsters = { make_foe(0x7001, target_x, 10.f), make_foe(0x7002, foe_x, 10.f) };
        for (auto& foe : fight.monsters) foe.stats.armor_class = -1000;
        actor.attack_mon = 0;
        actor.attack_player = -1;
        actor.seq = kChargeSeq;
        actor.seq_frame_ms = 40;
        actor.player.mode_ms = kNow - 3 * 40;
        actor.seq_loop = true;
        actor.smove = { target_x, 10.f, 5.f, true, false };
        actor.pmode_until = ~0u;
        actor.charge_next_do = kNow;
    };
    const auto untouched = [&](std::size_t index) { return fight.monsters[index].life_fine() == (100 << 8); };

    // Its path ended, a pick in reach: the target, the run stopped, no strike; the sequence on to its end.
    run(10.6f, 20.f);
    fight.charge_do(kNow, true);
    assert(fight.melee_reach_to(fight.monsters[1], false, false));
    assert(actor.attack_mon == 1 && !actor.smove.active && !actor.seq_loop && actor.charge_next_do == 0);
    assert(fight.seq_at(kNow) == 3 && actor.pmode_until == kNow - 3 * 40 + 15 * 40 && untouched(1));
    std::puts("OK: a Charge cut short takes the next unit in reach as its target, and no do strikes it");

    // None in reach: the skill ends a frame on.
    run(10.6f + 0.2f * 2, 20.f);
    fight.charge_do(kNow, true);
    assert(!fight.melee_reach_to(fight.monsters[1], false, false));
    assert(actor.attack_mon == 0 && !actor.smove.active && !actor.seq_loop && actor.pmode_until == kNow + 40 && actor.charge_next_do == 0);
    std::puts("OK: a Charge cut short with none in reach ends a frame on");

    // Running out of reach: a do a frame on; 7 frames into the lap, row 0 again.
    run(20.f, 20.f);
    fight.charge_do(kNow, false);
    assert(actor.seq_loop && actor.smove.active && actor.charge_next_do == kNow + 40 && fight.seq_at(kNow) == 3 && actor.pmode_until == ~0u);
    actor.player.mode_ms = kNow - 7 * 40;
    fight.charge_do(kNow, false);
    assert(actor.seq_loop && actor.player.mode_ms == kNow && fight.seq_at(kNow) == 0 && actor.charge_next_do == kNow + 40);
    std::puts("OK: Charge's run does every frame and starts its lap over after 7");

    // In reach: row 8, the move stopped, no strike yet; a frame on the attack's do strikes, from row 7 to the end.
    run(20.f, 10.6f);
    fight.charge_do(kNow, false);
    assert(!actor.seq_loop && !actor.smove.active && fight.seq_at(kNow) == 8 && actor.charge_next_do == kNow + 40 && untouched(0));
    fight.charge_do(kNow + 40, false);
    assert(fight.seq_at(kNow + 40) == 7 && actor.pmode_until == kNow + 40 + 8 * 40 && actor.charge_next_do == 0 && !untouched(0));
    std::puts("OK: Charge strikes a frame after it reaches, then plays its attack from row 7");

    // A charged player gone (hero_of finds none): its arrival is the path's end too, so the skill ends a frame on.
    auto& charge = test.skill(107, "Charge");
    charge.srvdofunc = d2d::rules::ServerDoFunction::kCharge;
    run(20.f, 20.f);
    actor.swing_skill = charge.id;
    actor.attack_mon = -1;
    actor.attack_player = 0x7777;
    actor.smove = { 10.3f, 10.f, 5.f, true, false };
    fight.skill_step(kNow, 0.04f);
    assert(!actor.seq_loop && !actor.smove.active && actor.pmode_until == kNow + 40 && actor.charge_next_do == 0);
    std::puts("OK: a Charge whose target left ends at its path's end");

    // A death mid-run leaves no do for the next swing.
    run(20.f, 20.f);
    fight.die(kNow);
    assert(actor.charge_next_do == 0 && !actor.seq_loop);
    std::puts("OK: a death ends a Charge's do");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_run_end: %s\n", error.what());
    return 1;
}
