// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What a finisher's charges add (FUN_005d3ac0 / FUN_005d3ba0): the sum of
// rules::charge_bonus over the charges, as Fight::add_charges takes it, against
// game.exe's own hit record (tools/emu/charge_damage.py). The element is rolled
// in game.exe's record and in d2d's blow, so only its range is checked here.

#include <skills.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <utility>

using namespace d2d::rules;

namespace {

struct DamageRow { int state, skill, prgdam, par1, par2, par5, etype; };
struct DamageCase { const char* held; const char* record; int physical; };
#include "charge_damage_cases.inc"

// The record's ED, life and mana leech, freeze length and converted physical, as d2d's charge bonuses sum to.
std::string charged(const DamageCase& fixture) {
    int damage = 0, life = 0, mana = 0, freeze = 0, conv_pct = 0;
    std::istringstream line{ fixture.held };
    for (std::string entry; line >> entry;) {
        int state = 0, count = 0, stored = 0, current = 0, calc = 0, low = 0, high = 0, length = 0;
        const bool read = std::sscanf(entry.c_str(), "%d:%d:%d:%d:%d:%d:%d:%d", &state, &count, &stored, &current, &calc, &low, &high, &length) == 8;
        assert(read);
        const auto* row = std::ranges::find(kDamageRows, state, &DamageRow::state);
        assert(row != std::end(kDamageRows));
        SkillTables tables;
        Skill skill;
        skill.id = 0;
        skill.prgdam = row->prgdam;
        skill.par[0] = row->par1;
        skill.par[1] = row->par2;
        skill.par[4] = row->par5;
        skill.etype = row->etype == 4 ? 2 : row->etype == 2 ? 1 : 0;   // d2d's fire, lightning, cold
        skill.hitshift = 8;
        skill.emin = low;
        skill.emax = high;
        skill.elen = length;
        std::string error;
        skill.calc[0] = compile_calc(std::to_string(calc), tables.names, &error);
        tables.rows.push_back(std::move(skill));
        const auto bonus = charge_bonus(tables, tables.rows.front(), CalcEnv{}, std::max(stored, current), count);
        if (bonus.etype >= 0) assert(bonus.elem_lo == low && bonus.elem_hi == high);
        damage += bonus.ed_pct;
        life += bonus.life_steal;
        mana += bonus.mana_steal;
        freeze += bonus.freeze_len;
        if (conv_pct == 0) conv_pct = bonus.conv_pct;
    }
    const auto converted = std::int64_t(fixture.physical) * std::clamp(conv_pct, 0, 100) / 100;
    return std::to_string(damage) + " " + std::to_string(life) + " " + std::to_string(mana) + " " + std::to_string(freeze) + " " + std::to_string(converted);
}

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& fixture : kDamageCases)
        if (const auto got = charged(fixture); got != fixture.record) {
            std::printf("%s (%d): %s, game.exe %s\n", fixture.held, fixture.physical, got.c_str(), fixture.record);
            ++wrong;
        }
    assert(wrong == 0);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_damage: %s\n", error.what());
    return 1;
}
