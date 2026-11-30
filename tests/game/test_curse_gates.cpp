// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_005c3420 (curses and Taunt), FUN_005d8510 (Taunt) and FUN_005c31f0
// (Attract), verified against game.exe 1.14d by tools/emu/curse_gates.py:
//   * Curses (srvdofunc 30) require MonStats2 mWL (can_walk), monster data
//     +0x16 bit 0x20 clear (not a Possessed champion, FUN_005a1230),
//     targetable and alive; Dim Vision / Terror also require swaps_ai.
//   * Taunt (srvdofunc 71) requires curse_takes, not neutral, and swaps_ai
//     before put_state (so rejected bosses/champions keep their leader).
//   * Attract (srvdofunc 59) requires evil, alive, and swaps_ai before
//     flipping alignment, putting the state, or luring nearby monsters.
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <montypes.hpp>
#include <pets.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

Monster make_monster(int id, int type, float pos_x, float pos_y, d2d::rules::Boss boss = d2d::rules::Boss::none) {
    Monster monster;
    monster.id = id;
    monster.type = type;
    monster.boss = boss;
    monster.hit_points = 100;
    monster.stats.hit_points = 100;
    monster.unit.x = pos_x;
    monster.unit.y = pos_y;
    monster.mode = "NU";
    return monster;
}

}   // namespace

int main() try {
    // Pure rule checks (rules::monster_data_flags and rules::curse_takes).
    {
        d2d::rules::MonType walking;
        walking.can_walk = true;
        d2d::rules::MonType stationary;
        stationary.can_walk = false;
        const d2d::rules::CorpseState alive{ .mode = 1, .flags = d2d::rules::monster_data_flags(d2d::rules::Boss::champion, false), .targetable = true };
        const d2d::rules::CorpseState possessed{ .mode = 1, .flags = d2d::rules::monster_data_flags(d2d::rules::Boss::champion, true), .targetable = true };
        const d2d::rules::CorpseState untargetable{ .mode = 1, .flags = 0, .targetable = false };
        const d2d::rules::CorpseState dead{ .mode = 0xc, .flags = 0, .targetable = true };
        assert((possessed.flags & 0x20) == 0x20 && (alive.flags & 0x20) == 0);
        assert(d2d::rules::curse_takes(walking, alive));
        assert(!d2d::rules::curse_takes(walking, possessed));
        assert(!d2d::rules::curse_takes(stationary, alive));
        assert(!d2d::rules::curse_takes(walking, untargetable));
        assert(!d2d::rules::curse_takes(walking, dead));
    }

    d2d::test::TestData test;
    constexpr int kAmplify = 66, kDimVision = 71, kAttract = 86, kTaunt = 137;
    const d2d::rules::Calc kRange{ { { d2d::rules::Calc::Const, 10 } } };
    const d2d::rules::Calc kLength{ { { d2d::rules::Calc::Const, 100 } } };
    {
        auto& skill = test.skill(kAmplify, "Amplify Damage");
        skill.srvdofunc = d2d::rules::ServerDoFunction::kCurse;
        skill.auratarget = "amplifydamage";
        skill.aurarange = kRange;
        skill.auralen = kLength;
    }
    {
        auto& skill = test.skill(kDimVision, "Dim Vision");
        skill.srvdofunc = d2d::rules::ServerDoFunction::kCurse;
        skill.auratarget = "dimvision";
        skill.aurarange = kRange;
        skill.auralen = kLength;
    }
    {
        auto& skill = test.skill(kAttract, "Attract");
        skill.srvdofunc = d2d::rules::ServerDoFunction::kAttract;
        skill.auratarget = "attract";
        skill.aurarange = kRange;
        skill.auralen = kLength;
    }
    {
        auto& skill = test.skill(kTaunt, "Taunt");
        skill.srvdofunc = d2d::rules::ServerDoFunction::kTaunt;
        skill.auratarget = "taunt";
        skill.auralen = kLength;
    }
    const auto& amp = *test.data.skills.get(kAmplify);
    const auto& dim = *test.data.skills.get(kDimVision);
    const auto& attract = *test.data.skills.get(kAttract);
    const auto& taunt = *test.data.skills.get(kTaunt);

    for (const char* name : { "amplifydamage", "dimvision", "attract", "taunt" }) test.state(name, true);

    auto& walker_type = test.data.monsters.types.emplace_back();
    walker_type.can_walk = true;
    walker_type.switch_ai = true;

    auto& static_type = test.data.monsters.types.emplace_back();
    static_type.can_walk = false;
    static_type.switch_ai = true;

    auto& boss_type = test.data.monsters.types.emplace_back();
    boss_type.can_walk = true;
    boss_type.switch_ai = true;
    boss_type.boss_column = true;

    Level moor;
    moor.id = 2;
    moor.ds1 = d2d::ds1::Map(16, 16, 1, 1);

    World world(&test.data, -1, -1);
    world.level = &moor;
    world.fight.enter(&moor);
    auto& caster = world.lead();
    caster.player.x = 5.0f;
    caster.player.y = 5.0f;
    constexpr std::uint32_t kNow = 4000;

    // 0: normal walker, 1: non-possessed champion, 2: Possessed champion,
    // 3: stationary (no mWL), 4: act boss (boss_column), 5: bystander for Attract lure.
    auto& monsters = world.fight.monsters;
    monsters.push_back(make_monster(10, 0, 5.2f, 5.2f));
    monsters.push_back(make_monster(11, 0, 5.2f, 5.2f, d2d::rules::Boss::champion));
    monsters.push_back(make_monster(12, 0, 5.2f, 5.2f, d2d::rules::Boss::champion));
    monsters[2].mods.push_back(d2d::rules::umod::possessed);
    monsters.push_back(make_monster(13, 1, 5.2f, 5.2f));
    monsters.push_back(make_monster(14, 2, 5.2f, 5.2f));
    monsters.push_back(make_monster(15, 0, 5.4f, 5.2f));
    monsters[1].leader = 0;
    monsters[2].leader = 0;

    // 1. Amplify Damage (kCurse, FUN_005c3420): hits normal, plain champion, act boss; skips Possessed and stationary.
    const Fight::Caster amp_cast{ 5.0f, 5.0f, 1, -1, 5.2f, 5.2f, false };
    world.fight.spot(amp, kNow, amp_cast);
    assert(monsters[0].curse.skill == kAmplify);
    assert(monsters[1].curse.skill == kAmplify);
    assert(monsters[2].curse.skill < 0);   // Possessed champion immune to curses
    assert(monsters[3].curse.skill < 0);   // no mWL (can_walk == false) immune to curses
    assert(monsters[4].curse.skill == kAmplify);

    // 2. Dim Vision (kCurse special AI): hits normal only; skips champion, Possessed, stationary, boss.
    for (auto& monster : monsters) monster.curse = {};
    world.fight.spot(dim, kNow, amp_cast);
    assert(monsters[0].curse.skill == kDimVision);
    assert(monsters[1].curse.skill < 0);
    assert(monsters[2].curse.skill < 0);
    assert(monsters[3].curse.skill < 0);
    assert(monsters[4].curse.skill < 0);

    // 3. Taunt (kTaunt, FUN_005d8510 + FUN_005c3420): rejected targets neither take Taunt nor lose their leader.
    for (auto& monster : monsters) { monster.curse = {}; monster.leader_lost = false; }
    for (const int rejected : { 1, 2, 3, 4 }) {
        caster.attack_mon = rejected;
        const Fight::Caster taunt_cast{ 5.0f, 5.0f, 1, rejected, 5.2f, 5.2f, false };
        world.fight.spot(taunt, kNow, taunt_cast);
        assert(monsters[std::size_t(rejected)].curse.skill < 0);
        assert(!monsters[std::size_t(rejected)].leader_lost);
    }
    caster.attack_mon = 0;
    const Fight::Caster taunt_normal{ 5.0f, 5.0f, 1, 0, 5.2f, 5.2f, false };
    world.fight.spot(taunt, kNow, taunt_normal);
    assert(monsters[0].curse.skill == kTaunt && monsters[0].leader_lost);

    // 4. Attract (kAttract, FUN_005c31f0): rejected champion/Possessed/stationary/boss keep align 0 and do not lure bystander.
    for (auto& monster : monsters) { monster.curse = {}; monster.align = 0; monster.set_kind = 0; monster.set_id = 0; }
    for (const int rejected : { 1, 2, 3, 4 }) {
        caster.attack_mon = rejected;
        const Fight::Caster attract_cast{ 5.0f, 5.0f, 1, rejected, 5.2f, 5.2f, false };
        world.fight.spot(attract, kNow, attract_cast);
        assert(monsters[std::size_t(rejected)].curse.skill < 0);
        assert(monsters[std::size_t(rejected)].align == 0);
        assert(monsters[5].set_kind == 0);
    }
    caster.attack_mon = 0;
    const Fight::Caster attract_normal{ 5.0f, 5.0f, 1, 0, 5.2f, 5.2f, false };
    world.fight.spot(attract, kNow, attract_normal);
    assert(monsters[0].curse.skill == kAttract && monsters[0].align == 1);
    assert(monsters[5].set_kind == 2 && monsters[5].set_id == monsters[0].id);

    // 5. Differential check: every game.exe oracle row in tests/curse_gates_cases.inc
    //    (generated by tools/emu/curse_gates.py --inc) matched against Fight::spot.
    struct OracleCase {
        int gate, can_walk, possessed, targetable, dead, hostile, align, swappable, taken;
    };
    static constexpr OracleCase kOracleCases[] = {
#include "../curse_gates_cases.inc"
    };
    for (const auto& row : kOracleCases) {
        monsters.clear();
        const int type = row.can_walk == 0 ? 1 : row.swappable == 0 ? 2 : 0;
        const auto boss = row.possessed ? d2d::rules::Boss::champion : d2d::rules::Boss::none;
        Monster target = make_monster(100, type, 5.2f, 5.2f, boss);
        if (row.possessed) target.mods.push_back(d2d::rules::umod::possessed);
        if (!row.targetable) target.buried = true;
        if (row.dead) { target.hit_points = 0; target.mode = "DT"; }
        target.align = row.align;
        monsters.push_back(std::move(target));
        caster.attack_mon = 0;
        const Fight::Caster cast{ 5.0f, 5.0f, 1, 0, 5.2f, 5.2f, false };
        const auto& skill = row.gate == 0 ? amp : row.gate == 1 ? attract : taunt;
        const int expected_skill = row.gate == 0 ? kAmplify : row.gate == 1 ? kAttract : kTaunt;
        world.fight.spot(skill, kNow, cast);
        const bool got = monsters[0].curse.skill == expected_skill;
        assert(got == (row.taken != 0));
    }

    std::puts("OK: curses, Taunt and Attract enforce FUN_005c3420, FUN_005d8510 and FUN_005c31f0 gates");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_curse_gates: %s\n", error.what());
    return 1;
}
