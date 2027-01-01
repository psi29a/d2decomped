// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What Frenzy's blow (FUN_005d8b10) and Leap Attack's strike (FUN_005da660) put in their record, as
// Fight::skill_swing builds it: the to-hit, calc1's damage %, calc4's conversion and Leap Attack's knockback. The
// values are game.exe's (tools/emu/frenzy_record.py); the skill rows are made up.

#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct Case {
    int leap, level, tohit, levtohit, calc1, calc4, etype, result_flags, hit_class, hit;
    int bonus, damage, conv_etype, conv_pct, knockback, record_class, srcdam;
};
constexpr Case kCases[] = {
#include "frenzy_record_cases.inc"
};

constexpr int kSkill = 5;

// ElemTypes.txt's id as Skill::etype: none, fire, ltng, mag, cold, pois.
constexpr int kElement[] = { -1, 0, 1, 4, 2, 3 };

d2d::rules::Calc constant(int value) {
    d2d::rules::Calc calc;
    calc.code = { { d2d::rules::Calc::Const, value } };
    return calc;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    Character character;
    character.character_class = d2d::d2s::kBarbarian;
    character.name = "Barbarian";
    character.stats.values[d2d::d2s::kLevel] = 30;
    World world(&test.data, -1, -1);
    world.enter(character);

    int checked = 0, hits = 0;
    for (const auto& row : kCases) {
        auto& skill = test.skill(kSkill, row.leap != 0 ? "Leap Attack" : "Frenzy");
        skill.srvstfunc = row.leap != 0 ? d2d::rules::ServerStartFunction::kLeapAttack : d2d::rules::ServerStartFunction::kNone;
        skill.srvdofunc = row.leap != 0 ? d2d::rules::ServerDoFunction::kLeapAttack : d2d::rules::ServerDoFunction::kFrenzy;
        skill.tohit = row.tohit;
        skill.levtohit = row.levtohit;
        skill.calc[0] = constant(row.calc1);
        skill.calc[1] = constant(999);                    // neither blow reads calc2
        skill.calc[3] = constant(row.calc4);
        skill.etype = kElement[row.etype];
        skill.result_flags = row.result_flags;
        skill.hit_class = row.hit_class;
        const auto swing = world.fight.skill_swing(skill, row.level, {}, true);
        assert(swing.ar_pct == row.bonus);
        ++checked;
        if ((row.hit & 1) == 0) continue;                 // no hit: nothing is built from the row
        assert(swing.ed_pct == row.damage);
        assert(swing.flat == 0);
        assert(swing.conv_type == kElement[row.conv_etype]);
        if (row.conv_etype != 0) assert(swing.conv_pct == row.conv_pct);
        assert(swing.knockback == (row.knockback != 0));
        assert(swing.srcdam == row.srcdam);
        // Leap Attack's record carries the weapon's class (FUN_00623c20), which d2d ORs the row's (0) into.
        if (row.leap == 0) assert(swing.hit_class == row.record_class);
        else assert(swing.hit_class == 0);
        ++hits;
    }
    std::printf("frenzy record: %d cases, %d hits\n", checked, hits);
    assert(checked > 0 && hits > 0);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
