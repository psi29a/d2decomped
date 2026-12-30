// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The server hit functions of a monster's missile that read its skill or its target, through the real
// missiles_update, on made-up rows and on game.exe's own answers (tools/emu/monster_hit_rest.py inc):
// - hit 10 (FUN_005aa650, the knights' Bone Spirit): a guided one passes by every unit but its target.
// - hit 13 (FUN_005aa8b0, the glacial spikes): its area over the skill's aurarangecalc, the cold auralencalc
//   frames long, and no blow of its own.
// - hit 4 (FUN_005b07a0, the archers' arrows): the arrow's blow, then HitSubMissile1 with the arrow's skill's
//   element, whose hit 1 goes off round where the arrow was.
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <missile_flight.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <test_data.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kSkill = 0x40;                  // the oracle's

struct GuidedCase { int guided, its_target, returned; };
struct SpikeCase { int cold, par1, par2, range, length, has_skill, radius, frames; };
struct ArrowCase { int subs, skill, level, at_once, returned; };
#include "monster_hit_rest_cases.inc"

// One update frame at `now_ms`, its shooter's unit found.
void frame(const Level& level, std::vector<Missile>& missiles, std::span<Foe> foes, std::uint32_t now_ms, const d2d::rules::SkillTables& skills) {
    d2d::rules::Rng rng(7);
    d2d::rules::Rng owner_seed(3);
    missiles_update(level, missiles, foes, rng, now_ms, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {},
                    [&](int) -> d2d::rules::Rng* { return &owner_seed; }, NoLeech{}, NoHeal{}, NoUndrawn{}, nullptr, nullptr, &skills);
}

// A monster's standing missile of `info` at (4.1, 4.1), skill kSkill at level 1.
Missile shot(const GameData::MissileInfo& info) {
    Missile missile;
    missile.info = &info;
    missile.x = missile.y = 4.1f;
    missile.born = 0; missile.dies = 4000;
    missile.owner = 7;
    missile.skill = kSkill;
    missile.level = 1;
    missile.src.no_hit_roll = true;
    missile.src.unblockable = true;
    return missile;
}

// A foe `off` subtiles east of the missile's own (its subtile is 20), with `id`.
Foe foe_off(int off, int id) {
    Foe foe;
    foe.x = (20.5f + float(off)) / 5; foe.y = 4.1f;
    foe.id = id;
    return foe;
}

// Hit 10 as game.exe answered: 4 flies on past the unit, 3 is spent on it.
void guided_cases(const Level& open, const d2d::rules::SkillTables& skills) {
    GameData::MissileInfo spirit;
    spirit.hit_func = 10;
    for (const auto& row : kGuided) {
        std::array foes{ foe_off(0, row.its_target ? 5 : -3) };
        std::vector missiles{ shot(spirit) };
        missiles[0].target_id = row.guided ? 5 : -1;
        missiles[0].src.elements[0] = { 0, 100, 4, 4, 0, "A2" };
        frame(open, missiles, foes, 40, skills);
        const bool passed = row.returned == 4;
        assert(missiles.size() == (passed ? 1u : 0u) && foes[0].damage == (passed ? 0 : 4));
    }
}

// Hit 13's walks as game.exe made them, off a flight's end: how far, and how long the cold. The record's own
// length is 0 here, as the oracle's.
void spike_cases(const Level& open, d2d::test::TestData& fixture) {
    for (const auto& row : kSpikes) {
        auto& skill = fixture.skill(kSkill, "Spike");
        skill.aurarange = d2d::rules::compile_calc(std::to_string(row.range), fixture.data.skills.names);
        skill.auralen = d2d::rules::compile_calc(std::to_string(row.length), fixture.data.skills.names);
        GameData::MissileInfo spike;
        spike.hit_func = 13; spike.result_flags = 5; spike.hit_par1 = row.par1; spike.hit_par2 = row.par2;
        const int reach = row.radius < 0 ? 1 : row.radius;
        std::array foes{ foe_off(reach, -2), foe_off(reach + 1, -3) };
        std::vector missiles{ shot(spike) };
        missiles[0].dies = 40;
        if (!row.has_skill) missiles[0].skill = -1;
        missiles[0].src.elements[0] = { row.cold ? 2 : 0, 100, 6, 6, 0, "A2" };
        frame(open, missiles, foes, 40, fixture.data.skills);
        assert(foes[0].damage == (row.radius < 0 ? 0 : 6) && foes[0].chill_ticks == row.frames && foes[1].damage == 0);
    }
}

// Hit 4's sub as game.exe made it: how many, whose skill and level, none of their hits at once, and the arrow
// (returned 3) dealing its own blow.
void arrow_cases(const Level& open, const d2d::rules::SkillTables& skills) {
    GameData::MissileInfo blast;
    blast.hit_func = 1; blast.hit_par1 = 5; blast.result_flags = 5; blast.range = 1; blast.missile_skill = true;
    GameData::MissileInfo arrow;
    arrow.hit_func = 4; arrow.hit_sub_info = &blast;
    for (const auto& row : kArrows) {
        std::array foes{ foe_off(0, -2), foe_off(3, -3) };
        std::vector missiles{ shot(arrow) };
        missiles[0].skill = row.skill; missiles[0].level = row.level;
        missiles[0].src.elements[0] = { 0, 100, 4, 4, 0, "A2" };
        frame(open, missiles, foes, 40, skills);
        assert(row.returned == 3 && foes[0].damage == 4 && int(missiles.size()) == row.subs);
        for (const auto& made : missiles) assert(made.info == &blast && made.skill == row.skill && made.level == row.level);
        assert((foes[1].damage > 0) == (row.at_once > 0));
    }
}

}  // namespace

// Hits 10, 13 and 4 of a monster's missile (FUN_005aa650, FUN_005aa8b0, FUN_005b07a0).
int main() try {
    Level open;
    open.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    open.walk.assign(40 * 40, 0);
    d2d::test::TestData fixture;
    auto& skill = fixture.skill(kSkill, "Spike");
    skill.aurarange = d2d::rules::compile_calc("4", fixture.data.skills.names);
    skill.auralen = d2d::rules::compile_calc("75", fixture.data.skills.names);
    skill.etype = 0; skill.emin = 9; skill.emax = 9; skill.hitshift = 8;
    const auto& skills = fixture.data.skills;

    // Hit 10: the unit met first is not its target; it flies on to the one that is. With no target, the first.
    {
        GameData::MissileInfo spirit;
        spirit.hit_func = 10;
        for (const int target : { 5, -1 }) {
            std::array foes{ foe_off(0, -3), foe_off(0, 5) };
            std::vector missiles{ shot(spirit) };
            missiles[0].target_id = target;
            missiles[0].src.elements[0] = { 0, 100, 4, 4, 0, "A2" };
            frame(open, missiles, foes, 40, skills);
            assert(missiles.empty());
            assert(foes[0].damage == (target == 5 ? 0 : 4) && foes[1].damage == (target == 5 ? 4 : 0));
        }
    }
    // Hit 13: the struck unit takes the area's record alone (once), as do those within the skill's 4 subtiles,
    // chilled for its 75 frames; past them nothing. At the flight's end with no unit, the same.
    for (const bool touched : { true, false }) {
        GameData::MissileInfo spike;
        spike.hit_func = 13; spike.result_flags = 5;
        std::array foes{ foe_off(touched ? 0 : 1, -2), foe_off(4, -3), foe_off(5, 11) };
        std::vector missiles{ shot(spike) };
        missiles[0].src.elements[0] = { 2, 100, 6, 6, 125, "A2" };
        if (!touched) missiles[0].dies = 40;
        frame(open, missiles, foes, 40, skills);
        assert(missiles.empty());
        for (const auto& foe : std::span(foes).first(2)) assert(foe.damage == 6 && foe.hits == 1 && foe.chill_ticks == 75);
        assert(foes[2].damage == 0 && foes[2].chill_ticks == 0);
    }
    // Hit 4: the unit struck takes the arrow (4), then the sub's hit 1 goes off round the arrow's spot with the
    // arrow's skill's 9 fire: the struck unit again and one 5 subtiles off, not one 6 off. At the flight's end
    // with no unit, the sub alone.
    for (const bool touched : { true, false }) {
        GameData::MissileInfo blast;
        blast.hit_func = 1; blast.hit_par1 = 5; blast.result_flags = 5; blast.range = 1; blast.missile_skill = true;
        GameData::MissileInfo arrow;
        arrow.hit_func = 4; arrow.hit_sub_info = &blast; arrow.collide_kill = true;
        std::array foes{ foe_off(touched ? 0 : 3, -2), foe_off(-5, -3), foe_off(-6, 11) };
        std::vector missiles{ shot(arrow) };
        missiles[0].src.elements[0] = { 0, 100, 4, 4, 0, "A2" };
        if (!touched) missiles[0].dies = 40;
        frame(open, missiles, foes, 40, skills);
        assert(missiles.size() == 1 && missiles[0].info == &blast);
        assert(foes[0].damage == (touched ? 4 : 0) && foes[1].damage == 0);
        frame(open, missiles, foes, 80, skills);
        assert(missiles.empty());
        assert(foes[0].damage == (touched ? 13 : 9) && foes[1].damage == 9 && foes[2].damage == 0);
    }
    guided_cases(open, skills);
    arrow_cases(open, skills);
    spike_cases(open, fixture);                        // last: it rewrites the skill's calcs
    std::puts("monster missile skill hits: 10, 13 and 4 ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
