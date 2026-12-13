// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for Aura Enchanted boss aura deduplication, walk
// filters, and no_aura gating (FUN_0056b740, FUN_0056b7e0 -> FUN_0056b3e0,
// FUN_005cedc0 -> FUN_0056e970): replays frozen game.exe 1.14d oracle cases
// from tests/boss_aura_stack_cases.inc against Fight::update_fighters and
// Fight::monster_auras.

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <vector>

using namespace d2d::game;

namespace {

#include "../boss_aura_stack_cases.inc"

const char* state_name(int state) {
    switch (state) {
        case 11: return "holywindcold";
        case 33: return "might";
        case 49: return "fanaticism";
        default: return "other";
    }
}

// Returns val1 when lvl == lvl1, else val2.
d2d::rules::Calc level_pick(int lvl1, int val1, int val2) {
    using d2d::rules::Calc;
    if (val1 == val2) return { { { Calc::Const, val1 } } };
    return { {
        { Calc::Operand, 16 },
        { Calc::Const, lvl1 },
        { Calc::Eq, 0 },
        { Calc::Const, val1 },
        { Calc::Const, val2 },
        { Calc::Cond, 0 },
    } };
}

void install_boss_skills(d2d::test::TestData& test, const BossAuraSpec& first, const BossAuraSpec& second,
                         d2d::rules::ServerDoFunction kind) {
    const auto add_single = [&](const BossAuraSpec& spec) {
        auto& skill = test.skill(spec.skill, state_name(spec.state));
        skill.srvdofunc = kind;
        skill.aura = true;
        skill.aura_filter = spec.aurafilter;
        skill.aurastate = state_name(spec.state);
        skill.auratarget = state_name(spec.state);
        skill.aurarange.code = { { d2d::rules::Calc::Const, spec.radius } };
        skill.aurastat.fill(-1);
        if (spec.stat1 > 0) {
            skill.aurastat[0] = spec.stat1;
            skill.aura_calc[0].code = { { d2d::rules::Calc::Const, spec.val1 } };
        }
        if (spec.stat2 > 0) {
            skill.aurastat[1] = spec.stat2;
            skill.aura_calc[1].code = { { d2d::rules::Calc::Const, spec.val2 } };
        }
    };
    if (first.skill != second.skill) {
        add_single(first);
        add_single(second);
        return;
    }
    auto& skill = test.skill(first.skill, state_name(first.state));
    skill.srvdofunc = kind;
    skill.aura = true;
    skill.aura_filter = first.aurafilter;
    skill.aurastate = state_name(first.state);
    skill.auratarget = state_name(first.state);
    skill.aurarange = level_pick(first.level, first.radius, second.radius);
    skill.aurastat.fill(-1);
    if (first.stat1 > 0) {
        skill.aurastat[0] = first.stat1;
        skill.aura_calc[0] = level_pick(first.level, first.val1, second.val1);
    }
    if (first.stat2 > 0) {
        skill.aurastat[1] = first.stat2;
        skill.aura_calc[1] = level_pick(first.level, first.val2, second.val2);
    }
}

void block_line_mid(Level& level, int from_x, int from_y, int to_x, int to_y) {
    const int width = level.ds1.width() * 5;
    const int mid_x = (from_x + to_x) / 2;
    const int mid_y = (from_y + to_y) / 2;
    level.walk[std::size_t(mid_y * width + mid_x)] |= 0x04;
}

Monster make_mon(int type, int sub_x, int sub_y, int align, int aura, int aura_lvl) {
    Monster monster;
    monster.type = type;
    monster.hit_points = monster.stats.hit_points = 1000;
    monster.stats.level = 10;
    monster.unit.x = (float(sub_x) + 0.5f) / 5.f;
    monster.unit.y = (float(sub_y) + 0.5f) / 5.f;
    monster.align = align;
    monster.aura = aura;
    monster.aura_lvl = aura_lvl;
    return monster;
}

void run_enemy_player_case(const EnemyPlayerAuraCase& row) {
    d2d::test::TestData test;
    test.monster(1, "boss");
    install_boss_skills(test, row.boss1, row.boss2, d2d::rules::ServerDoFunction::kHolyFreeze);

    Level level;
    level.id = row.in_town ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &level;
    fight.enter(&level);

    constexpr int kOrigin = 100;
    actor.player.x = (float(kOrigin) + 0.5f) / 5.f;
    actor.player.y = (float(kOrigin) + 0.5f) / 5.f;
    actor.character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    actor.character.stats.values[d2d::d2s::kLife] = row.player_dead ? 0 : (100 << 8);
    actor.character.stats.values[d2d::d2s::kLevel] = 10;
    if (row.player_dead) actor.pmode = kModeDD;

    const int b1_x = kOrigin - row.boss1.dx, b1_y = kOrigin - row.boss1.dy;
    const int b2_x = kOrigin - row.boss2.dx, b2_y = kOrigin - row.boss2.dy;
    if (row.boss1.wall_blocks) block_line_mid(level, b1_x, b1_y, kOrigin, kOrigin);
    if (row.boss2.wall_blocks) block_line_mid(level, b2_x, b2_y, kOrigin, kOrigin);

    fight.monsters.push_back(make_mon(1, b1_x, b1_y, row.boss1.align, row.boss1.skill, row.boss1.level));
    fight.monsters.push_back(make_mon(1, b2_x, b2_y, row.boss2.align, row.boss2.skill, row.boss2.level));

    // Both bosses pulse (their list goes on the player there, Hero::boss_aura), then the player's stats.
    std::vector<Foe> foes{ fight.player_foe(1000) };
    fight.monster_auras(foes, 1000);
    fight.update_fighters(1000);
    const int got_vel = actor.player_combat.velocity_pct;
    const int got_atk = actor.player_combat.sias;
    const int got_anim = actor.other_rate - 100;
    if (got_vel != row.want_vel || got_atk != row.want_attack_rate || got_anim != row.want_other_anim) {
        std::fprintf(stderr, "FAIL enemy-player %s: got (%d, %d, %d) want (%d, %d, %d)\n",
                     row.name, got_vel, got_atk, got_anim,
                     row.want_vel, row.want_attack_rate, row.want_other_anim);
        assert(false);
    }
}

void run_friendly_monster_case(const FriendlyMonsterAuraCase& row) {
    d2d::test::TestData test;
    test.monster(1, "normal");
    auto& no_aura_mon = test.monster(2, "noaura");
    no_aura_mon.no_aura = true;
    install_boss_skills(test, row.boss1, row.boss2, d2d::rules::ServerDoFunction::kFriendlyAura);

    Level level;
    level.id = row.in_town ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &level;
    fight.enter(&level);

    constexpr int kOrigin = 100;
    actor.player.x = (float(kOrigin - 10) + 0.5f) / 5.f;
    actor.player.y = (float(kOrigin) + 0.5f) / 5.f;

    const int b1_x = kOrigin - row.boss1.dx, b1_y = kOrigin - row.boss1.dy;
    const int b2_x = kOrigin - row.boss2.dx, b2_y = kOrigin - row.boss2.dy;
    const int target_type = row.target_no_aura ? 2 : 1;

    std::size_t target_idx = 0;
    if (row.target_is_boss1) {
        fight.monsters.push_back(make_mon(target_type, b1_x, b1_y, row.boss1.align, row.boss1.skill, row.boss1.level));
        fight.monsters.push_back(make_mon(1, b2_x, b2_y, row.boss2.align, row.boss2.skill, row.boss2.level));
        target_idx = 0;
    } else {
        fight.monsters.push_back(make_mon(1, b1_x, b1_y, row.boss1.align, row.boss1.skill, row.boss1.level));
        fight.monsters.push_back(make_mon(1, b2_x, b2_y, row.boss2.align, row.boss2.skill, row.boss2.level));
        fight.monsters.push_back(make_mon(target_type, kOrigin, kOrigin, row.target_align, 0, 0));
        target_idx = 2;
    }

    std::vector<Foe> foes;
    fight.monster_auras(foes, 1000);
    const auto& target = fight.monsters[target_idx];
    if (target.aura_dmg != row.want_dmg || target.aura_th != row.want_tohit || target.aura_rate != row.want_rate) {
        std::fprintf(stderr, "FAIL friendly-monster %s: got (%d, %d, %d) want (%d, %d, %d)\n",
                     row.name, target.aura_dmg, target.aura_th, target.aura_rate,
                     row.want_dmg, row.want_tohit, row.want_rate);
        assert(false);
    }
}

void run_extra_checks() {
    // Converted/allied boss (align == 2) with Conviction (0xa583, kEnemies 0x8000) does not lower player resists.
    d2d::test::TestData test;
    test.monster(1, "boss");
    constexpr int kConviction = 123;
    auto& conv = test.skill(kConviction, "Conviction");
    conv.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    conv.aura = true;
    conv.aura_filter = 0xA583;
    conv.aurastate = "conviction";
    conv.auratarget = "conviction";
    conv.aurarange.code = { { d2d::rules::Calc::Const, 20 } };
    conv.aurastat.fill(-1);
    conv.aurastat[0] = 39;   // fireresist
    conv.aura_calc[0].code = { { d2d::rules::Calc::Const, -50 } };

    Level moor;
    moor.id = d2d::rules::level_ids::kBloodMoor;
    moor.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    moor.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &moor;
    fight.enter(&moor);
    actor.player.x = 20.1f; actor.player.y = 20.1f;

    fight.monsters.push_back(make_mon(1, 102, 100, 2, kConviction, 6));   // allied (converted)
    std::vector<Foe> foes(1);
    foes[0].alive = true;
    foes[0].x = actor.player.x; foes[0].y = actor.player.y;
    foes[0].fighter.res = { 50, 50, 50, 50 };
    foes[0].fighter.res_total = { 50, 50, 50, 50 };
    fight.monster_auras(foes, 1000);
    assert(foes[0].fighter.res[0] == 50);

    // Hostile boss (align == 0) with aura_lvl == 0 does not apply.
    fight.monsters[0].align = 0;
    fight.monsters[0].aura_lvl = 0;
    fight.monster_auras(foes, 1000);
    assert(foes[0].fighter.res[0] == 50);

    // Hostile boss with aura_lvl == 6 applies Conviction -50 fire resist.
    fight.monsters[0].aura_lvl = 6;
    fight.monster_auras(foes, 1000);
    assert(foes[0].fighter.res[0] == 0);
}

}  // namespace

int main() try {
    for (const auto& row : kEnemyPlayerAuraCases) run_enemy_player_case(row);
    for (const auto& row : kFriendlyMonsterAuraCases) run_friendly_monster_case(row);
    run_extra_checks();
    std::printf("OK: %zu enemy-player + %zu friendly-monster boss aura cases match game.exe\n",
                std::size(kEnemyPlayerAuraCases), std::size(kFriendlyMonsterAuraCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_boss_aura_stack: %s\n", error.what());
    return 1;
}
