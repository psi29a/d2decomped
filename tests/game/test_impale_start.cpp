// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What Impale's blow takes from its row (FUN_005dab40): the skill's rating, calc1 as the damage %, SrcDam and
// calc4 % of the row's element. Fight::skill_swing against game.exe's answers (tools/emu/impale_start.py); the
// skill rows are made up. The wear is test_zeal_chain's and ama_impale_wear's.

#include <character.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <iterator>

using namespace d2d::game;

namespace {

struct Case {
    int level, tohit, levtohit, calc1, calc4, etype, srcdam, found, foe, hit, flags;
    int started, rating, damage, record_srcdam, conv_etype, conv_pct, worn;
};
constexpr Case kCases[] = {
#include "impale_start_cases.inc"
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
    character.character_class = d2d::d2s::kAmazon;
    character.name = "Amazon";
    World world(&test.data, -1, -1);
    world.enter(character);
    int hits = 0;
    for (const auto& row : kCases) {
        auto& skill = test.skill(kSkill, "Impale");
        skill.srvstfunc = d2d::rules::ServerStartFunction::kImpale;
        skill.srvdofunc = d2d::rules::ServerDoFunction::kResolveHit;
        skill.tohit = row.tohit;
        skill.levtohit = row.levtohit;
        skill.calc[0] = constant(row.calc1);
        skill.calc[1] = constant(999);                    // the wear's chance and loss, not the blow's
        skill.calc[3] = constant(row.calc4);
        skill.etype = kElement[row.etype];
        skill.srcdam = row.srcdam;
        skill.result_flags = row.flags;
        const auto swing = world.fight.skill_swing(skill, row.level, {}, true);
        assert(row.started == 1);
        assert(swing.ar_pct == row.rating);
        assert(swing.flat == 0 && !swing.knockback && swing.stun_ticks == 0);
        if (row.hit == 0) continue;                       // game.exe builds nothing from the row on a miss
        assert(swing.ed_pct == row.damage);
        assert(swing.srcdam == row.record_srcdam);
        assert(swing.conv_type == kElement[row.conv_etype]);
        if (row.conv_etype != 0) assert(swing.conv_pct == row.conv_pct);
        ++hits;
    }
    std::printf("OK: %zu rows of FUN_005dab40 (%d blows)\n", std::size(kCases), hits);
    assert(hits > 0);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_impale_start: %s\n", error.what());
    return 1;
}
