// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zero-MPQ differential test for who Prayer's hitpoints aurastat heals
// (FUN_005cf010 -> FUN_0056b740 on the caster, FUN_0056b7e0 -> FUN_0056b3e0 on
// the rest, FUN_005cedc0): replays frozen game.exe 1.14d oracle cases from
// tests/prayer_heal_cases.inc against Fight::aura_pulse (the player's and the
// merc's Prayer). Other players (local co-op) aren't in Fight: a player-cast
// case with a player ally is skipped.

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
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
#include <utility>

using namespace d2d::game;

namespace {

#include "../prayer_heal_cases.inc"

constexpr int kPrayer = 99;
constexpr int kOrigin = 100;
constexpr int kModeAlive = 1;
constexpr int kModeDead = 0xC;

float centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

const char* mode_name(int mode) { return mode == kModeAlive ? "NU" : (mode == kModeDead ? "DD" : "DT"); }

void run_case(const PrayerHealCase& row) {
    const bool merc_cast = row.caster_kind == 1;
    int players = 0;
    for (int idx = 0; idx < row.count; ++idx) players += row.allies[idx].kind == 0 ? 1 : 0;
    if (!merc_cast && players > 0) return;   // other players aren't in Fight
    assert(players <= 1);

    d2d::test::TestData test;
    auto& skill = test.skill(kPrayer, "Prayer");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kFriendlyAura;
    skill.aura = true;
    skill.aura_filter = 0x12003;
    skill.aurarange.code = { { d2d::rules::Calc::Const, row.radius } };
    skill.perdelay_calc.code = { { d2d::rules::Calc::Const, 10 } };
    skill.aurastat.fill(-1);
    skill.aurastat[0] = d2d::d2s::kLife;
    skill.aura_calc[0].code = { { d2d::rules::Calc::Const, row.heal } };
    test.monster(1, "pet");
    test.monster(2, "guard").no_aura = true;

    Level level;
    level.id = row.in_town ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(std::size_t(40 * 5 * 40 * 5), 0);

    World world(&test.data, -1, -1);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &level;
    fight.enter(&level);
    fight.skill_level = [](int) { return 6; };
    fight.skill_base = [](int) { return 6; };

    auto& values = actor.character.stats.values;
    values[d2d::d2s::kMana] = 1000 << 8;
    actor.player.x = centre(kOrigin);
    actor.player.y = centre(kOrigin);
    if (merc_cast) {
        actor.merc = Monster{};
        actor.merc->type = 1;
        actor.merc->hit_points = row.caster_hp >> 8;
        actor.merc->unit.x = centre(kOrigin);
        actor.merc->unit.y = centre(kOrigin);
        actor.merc->mode = "NU";
        actor.merc_st.life = row.caster_maxhp >> 8;
        actor.merc_ids = { kPrayer };
        actor.merc_levels = { 6 };
        actor.merc_aura = kPrayer;
        actor.merc_aura_next = 0;
        actor.aura = 0;
        values[d2d::d2s::kLife] = 0;
        values[d2d::d2s::kMaxLife] = 0;
        actor.player.x = centre(kOrigin + 300);   // out of every radius unless a player ally sets it
        actor.player.y = centre(kOrigin + 300);
    } else {
        values[d2d::d2s::kLife] = row.caster_hp;
        values[d2d::d2s::kMaxLife] = row.caster_maxhp;
        actor.aura = kPrayer;
        actor.aura_next = 0;
    }

    const auto check = [&](const char* who, int got, int want) {
        if (got == want) return;
        std::fprintf(stderr, "FAIL %s: %s hp=%d want=%d\n", row.name, who, got, want);
        assert(got == want);
    };

    int pet_slots[3] = { -1, -1, -1 };
    for (int idx = 0; idx < row.count; ++idx) {
        const auto& spec = row.allies[idx];
        if (spec.kind == 0) {
            actor.player.x = centre(kOrigin + spec.dx);
            actor.player.y = centre(kOrigin + spec.dy);
            values[d2d::d2s::kLife] = spec.hp;
            values[d2d::d2s::kMaxLife] = spec.maxhp;
            continue;
        }
        if (spec.align != 2) {   // a monster of the other side isn't a pet: Fight heals none, and game.exe's filter leaves it
            check("other side's monster untouched in game.exe", spec.hp, row.want_hp[idx + 1]);
            continue;
        }
        Fight::Pet pet;
        pet.monster.type = spec.no_aura ? 2 : 1;
        pet.monster.id = 500 + idx;
        pet.monster.align = 2;
        pet.monster.stats.hit_points = spec.maxhp >> 8;
        pet.monster.hit_points = spec.mode == kModeAlive ? spec.hp >> 8 : 0;
        pet.monster.mode = mode_name(spec.mode);
        pet.monster.unit.x = centre(kOrigin + spec.dx);
        pet.monster.unit.y = centre(kOrigin + spec.dy);
        pet.where = &level;
        pet_slots[idx] = int(actor.pets.size());
        actor.pets.push_back(std::move(pet));
    }

    fight.aura_pulse(1000);
    check("caster", merc_cast ? actor.merc->hit_points << 8 : int(values[d2d::d2s::kLife]), row.want_hp[0]);
    for (int idx = 0; idx < row.count; ++idx) {
        const auto& spec = row.allies[idx];
        if (spec.kind == 0) {
            check("player", int(values[d2d::d2s::kLife]), row.want_hp[idx + 1]);
            continue;
        }
        if (spec.align != 2) continue;
        const auto& pet = actor.pets[std::size_t(pet_slots[idx])].monster;
        if (spec.mode != kModeAlive) {
            check("gone pet hit points", pet.hit_points, 0);
            check("gone pet untouched in game.exe", spec.hp, row.want_hp[idx + 1]);
        } else {
            check("pet", pet.life_fine(), row.want_hp[idx + 1]);
        }
    }
}

}  // namespace

int main() try {
    for (const auto& row : kPrayerHealCases) run_case(row);
    std::printf("test_prayer_heal: %zu cases ok\n", std::size(kPrayerHealCases));
    return 0;
} catch (const std::exception& err) {
    std::fprintf(stderr, "test_prayer_heal: %s\n", err.what());
    return 1;
}
