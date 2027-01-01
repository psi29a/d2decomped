// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What Static Field reaches and does (do 20, FUN_005c9800): aurarangecalc its radius, calc1 and calc2, and
// DifficultyLevels' StaticFieldMin only in an expansion game. Fight::spot on two monsters, one at the radius and
// one past it, with the numbers game.exe's do hands its walk (tools/emu/static_field_do.py). The data is made up.

#include <ai/units.hpp>
#include <character.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <level.hpp>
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

struct Case { int expansion, difficulty, calc1, calc2, range, radius, pct, low, floor; };
constexpr Case kCases[] = {
#include "static_field_do_cases.inc"
};

constexpr int kSkill = 5, kMonster = 1, kMaxLife = 1000;

d2d::rules::Calc constant(int value) {
    d2d::rules::Calc calc;
    calc.code = { { d2d::rules::Calc::Const, value } };
    return calc;
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    test.data.mon_bin.assign(0x200, std::size_t{ 0 });
    test.monster(kMonster, "fallen1");
    test.data.static_field_min = { 0, 33, 50 };
    auto& skill = test.skill(kSkill, "Static Field");
    skill.srvdofunc = d2d::rules::ServerDoFunction::kStaticField;
    skill.aura_filter = 0x8783;
    World world(&test.data, -1, -1);
    Level open;
    open.id = 2;
    open.ds1 = d2d::ds1::Map(32, 32, 1, 1);
    open.walk.assign(160 * 160, 0);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    world.level = &open;                                     // the fight reads the World's
    actor.player.x = actor.player.y = 10.1F;

    int struck = 0, spared = 0;
    for (const auto& row : kCases) {
        actor.character.header.status = row.expansion != 0 ? 0x20 : 0;
        fight.game_difficulty = row.difficulty;
        skill.calc[0] = constant(row.calc1);
        skill.calc[1] = constant(row.calc2);
        skill.aurarange = constant(row.range);
        // Life just over and just under each difficulty's floor, and full.
        for (const int life : { kMaxLife, kMaxLife / 2 + 1, kMaxLife / 2, kMaxLife / 3 + 1, kMaxLife / 3 }) {
            fight.monsters.clear();
            for (const int away : { row.radius, row.radius + 1 }) {   // subtiles east of the caster
                Monster made;
                made.type = kMonster;
                made.id = int(fight.monsters.size()) + 1;
                made.stats.hit_points = kMaxLife;
                made.hit_points = life;
                made.unit.x = actor.player.x + float(away) / 5.F;
                made.unit.y = actor.player.y;
                fight.add_monster(std::move(made));
            }
            fight.spot(skill, 40'000, { actor.player.x, actor.player.y, 1, -1, 0, 0 });
            for (std::size_t index = 0; index < fight.monsters.size(); ++index) {
                const auto& monster = fight.monsters[index];
                const bool reached = row.radius > 0 && index == 0;
                const int fine = reached ? d2d::rules::static_field_fine(life << 8, kMaxLife << 8, row.pct, row.low, row.floor, 0) : -1;
                const int want = fine < 0 ? life << 8 : (life << 8) - d2d::rules::resisted_fine(fine, 0);
                const int got = monster.alive() ? monster.life_fine() : 0;
                if (got != want) std::fprintf(stderr, "row %td life %d monster %zu: %d, not %d\n", &row - kCases, life, index, got, want);
                assert(got == want);
                if (got < life << 8) ++struck;
                else ++spared;
            }
        }
    }
    std::printf("OK: %zu rows of FUN_005c9800 (%d struck, %d spared)\n", std::size(kCases), struck, spared);
    assert(struck > 0 && spared > 0);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_static_field_do: %s\n", error.what());
    return 1;
}
