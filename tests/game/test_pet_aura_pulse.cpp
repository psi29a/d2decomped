// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for pet enemy-aura and Holy Freeze pulses
// (FUN_005cf3a0 -> FUN_005cf2a0, FUN_005d0920 -> FUN_005d07c0): replays frozen
// game.exe 1.14d oracle cases from tests/pet_aura_pulse_cases.inc against
// Fight::pet_aura, plus checks for no owner synergies and expired curses.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>

using namespace d2d::game;

namespace {

#include "../pet_aura_pulse_cases.inc"

void block_line_near(Level& level, int from_x, int from_y, int to_x, int to_y) {
    const int width = level.ds1.width() * 5;
    const int step_x = to_x > from_x ? 1 : (to_x < from_x ? -1 : 0);
    const int step_y = to_y > from_y ? 1 : (to_y < from_y ? -1 : 0);
    level.walk[std::size_t((to_y - step_y) * width + (to_x - step_x))] |= 0x04;
}

void run_case(const PetAuraPulseCase& row) {
    d2d::test::TestData test;
    constexpr int kAuraSkill = 102;
    auto& skill = test.skill(kAuraSkill, row.holy_freeze ? "Holy Freeze" : "Holy Fire");
    skill.srvdofunc = row.holy_freeze ? d2d::rules::ServerDoFunction::kHolyFreeze : d2d::rules::ServerDoFunction::kEnemyAura;
    skill.aura = true;
    skill.aura_filter = row.aurafilter;
    skill.aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
    skill.etype = row.etype == 4 ? 2 : 0;   // d2d Skill::etype: 0 fire, 2 cold
    skill.hitshift = 8;
    skill.emin = row.elem_lo >> 8;
    skill.emax = row.elem_hi >> 8;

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

    Fight::Pet pet;
    test.monster(1, "firegolem");
    pet.monster.type = 1;
    pet.monster.id = 500;
    pet.monster.hit_points = pet.monster.stats.hit_points = 1000;
    pet.monster.stats.level = 10;
    pet.monster.unit.x = (float(kOrigin) + 0.5f) / 5.f;
    pet.monster.unit.y = (float(kOrigin) + 0.5f) / 5.f;
    pet.monster.seed = d2d::rules::Rng{ row.pet_seed_lo };
    pet.where = &level;
    pet.aura = kAuraSkill;
    pet.aura_level = 6;
    pet.aura_next = 0;

    for (int idx = 0; idx < row.foe_count; ++idx) {
        const auto& spec = row.foes[idx];
        const int mon_type = 2 + idx;
        auto& info = test.monster(mon_type, "foe");
        info.prime_evil = spec.prime_evil != 0;
        info.no_aura = spec.no_aura != 0;
        info.diff[std::size_t(row.difficulty)].cold_effect = spec.cold_effect;

        Monster monster;
        monster.type = mon_type;
        monster.hit_points = monster.stats.hit_points = 1000;
        monster.stats.level = 10;
        monster.difficulty = row.difficulty;
        monster.align = spec.align;
        monster.seed = d2d::rules::Rng{ spec.seed_lo };
        const int sub_x = kOrigin + spec.dx, sub_y = kOrigin + spec.dy;
        monster.unit.x = (float(sub_x) + 0.5f) / 5.f;
        monster.unit.y = (float(sub_y) + 0.5f) / 5.f;
        if (spec.wall) block_line_near(level, kOrigin, kOrigin, sub_x, sub_y);
        fight.monsters.push_back(std::move(monster));
    }

    fight.pet_aura(pet, 1000);

    unsigned int got_hit_mask = 0;
    unsigned int got_shatter_mask = 0;
    for (int idx = 0; idx < row.foe_count; ++idx) {
        const auto& mon = fight.monsters[std::size_t(idx)];
        if (mon.hit_points < 1000) {
            got_hit_mask |= 1u << idx;
            const int dmg = 1000 - mon.hit_points;
            const int want_dmg = row.want_rolled >> 8;
            if (dmg != want_dmg) {
                std::fprintf(stderr, "FAIL %s: foe %d dmg=%d want=%d\n", row.name, idx, dmg, want_dmg);
                assert(false);
            }
        }
        if (mon.shatter) got_shatter_mask |= 1u << idx;
    }

    if (got_hit_mask != row.want_hit_mask || got_shatter_mask != row.want_shatter_mask
        || pet.monster.seed.low != row.want_pet_seed_lo) {
        std::fprintf(stderr, "FAIL %s: hit=%#x(want %#x) shatter=%#x(want %#x) seed=%#x(want %#x)\n",
                     row.name, got_hit_mask, row.want_hit_mask,
                     got_shatter_mask, row.want_shatter_mask,
                     pet.monster.seed.low, row.want_pet_seed_lo);
        assert(false);
    }
}

void run_extra_checks() {
    // 1. Owner synergies (Resist Fire) must NOT inflate Fire Golem's Holy Fire pulse.
    // 2. Expired Lower Resist curse (now_ms >= until) must NOT amplify the pulse.
    d2d::test::TestData test;
    constexpr int kHolyFire = 102, kResistFire = 100, kLowerResist = 91;
    test.skill(kResistFire, "Resist Fire");
    auto& holy_fire = test.skill(kHolyFire, "Holy Fire");
    holy_fire.srvdofunc = d2d::rules::ServerDoFunction::kEnemyAura;
    holy_fire.aura = true;
    holy_fire.aura_filter = 0xA783;
    holy_fire.aurarange.code = { { d2d::rules::Calc::Const, 10 } };
    holy_fire.etype = 0;
    holy_fire.hitshift = 8;
    holy_fire.emin = 100;
    holy_fire.emax = 100;
    // Synergy: skill(kResistFire, blvl) * 18% -> would add +360% if player calc_env() were used!
    holy_fire.edmg_sym.code = {
        { d2d::rules::Calc::Const, kResistFire },
        { d2d::rules::Calc::Const, 41 },
        { d2d::rules::Calc::Call, d2d::rules::kCalcSkill },
        { d2d::rules::Calc::Const, 18 },
        { d2d::rules::Calc::Mul, 0 },
    };

    auto& lower_resist = test.skill(kLowerResist, "Lower Resist");
    lower_resist.aurastat.fill(-1);
    lower_resist.aurastat[0] = 39;   // fireresist
    lower_resist.aura_calc[0].code = { { d2d::rules::Calc::Const, -50 } };

    test.monster(1, "firegolem");
    test.monster(2, "zombie");

    Level moor;
    moor.id = d2d::rules::level_ids::kBloodMoor;
    moor.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    moor.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &moor;
    fight.enter(&moor);
    fight.skill_base = [&](int id) { return id == kResistFire ? 20 : 0; };
    fight.skill_level = fight.skill_base;
    actor.player.x = 20.1f; actor.player.y = 20.1f;

    Fight::Pet pet;
    pet.monster.type = 1;
    pet.monster.id = 500;
    pet.monster.hit_points = pet.monster.stats.hit_points = 1000;
    pet.monster.stats.level = 10;
    pet.monster.unit.x = 20.1f; pet.monster.unit.y = 20.1f;
    pet.where = &moor;
    pet.aura = kHolyFire;
    pet.aura_level = 6;
    pet.aura_next = 0;

    Monster foe;
    foe.type = 2;
    foe.hit_points = foe.stats.hit_points = 1000;
    foe.stats.level = 10;
    foe.unit.x = 20.5f; foe.unit.y = 20.1f;
    foe.curse = { kLowerResist, 5, 500 };   // expired at now_ms = 1000!
    fight.monsters.push_back(std::move(foe));

    fight.pet_aura(pet, 1000);
    // Exact 100 fire damage: neither owner's +360% synergy nor expired -50% Lower Resist applied.
    assert(fight.monsters[0].hit_points == 900);
}

}  // namespace

int main() try {
    for (const auto& row : kPetAuraPulseCases) run_case(row);
    run_extra_checks();
    std::printf("OK: %zu pet aura pulse cases match game.exe\n", std::size(kPetAuraPulseCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_aura_pulse: %s\n", error.what());
    return 1;
}
