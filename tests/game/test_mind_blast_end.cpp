// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A conversion's end gives the monster its level and max life back, its life in
// proportion through game.exe's 32-bit multiply-divide, against FUN_005d7310's
// answers (tools/emu/mind_blast_end.py). Made-up rows (test_data.hpp): no game
// data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::game;

namespace {

struct EndCase { int level, old, converted, life, end_level, end_max, end_life; };
#include "../mind_blast_end_cases.inc"

}  // namespace

int main() try {
    d2d::test::TestData test;
    auto& skill = test.skill(1, "Turn");
    skill.auratarget = "conversion";
    for (const auto& fixture : kEndCases) {
        // A fraction of a point reads as the point above it (FUN_005d7310 takes life >> 8).
        for (const int frac : { 0, 1 }) {
            if (frac != 0 && fixture.life >= fixture.converted) continue;
            Monster monster;
            monster.own_level = fixture.level;
            monster.own_max_life = fixture.old;
            monster.stats.level = 1;
            monster.stats.hit_points = fixture.converted;
            monster.hit_points = fixture.life + frac;
            monster.life_frac = frac;
            Monster::SkillState slot{ skill.id, 1, 0 };
            end_state(test.data, monster, slot);
            assert(monster.stats.level == fixture.end_level && monster.stats.hit_points == fixture.end_max);
            // FUN_005d7310 also holds Mind Blast's monster to the converted max, which FUN_005d01a0 (Conversion)
            // doesn't; end_state can't tell them apart (assassin-verified.md), so those rows' life is left out.
            if (fixture.end_life != fixture.converted) assert(monster.hit_points == fixture.end_life);
        }
    }
    // Conversion's own end (FUN_005d01a0): no clamp. It holds no floor either, where end_state keeps a point, so the
    // rows that end under one are held to that; its max is the old one written as stored (assassin-verified.md).
    for (const auto& fixture : kConversionEnds) {
        for (const int frac : { 0, 1 }) {
            if (frac != 0 && fixture.life >= fixture.converted) continue;
            Monster monster;
            monster.own_level = fixture.level;
            monster.own_max_life = fixture.old;
            monster.stats.level = 1;
            monster.stats.hit_points = fixture.converted;
            monster.hit_points = fixture.life + frac;
            monster.life_frac = frac;
            Monster::SkillState slot{ skill.id, 1, 0 };
            end_state(test.data, monster, slot);
            assert(monster.stats.level == fixture.end_level && monster.stats.hit_points == fixture.end_max);
            assert(monster.hit_points == std::max(fixture.end_life, 1));
        }
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_mind_blast_end: %s\n", error.what());
    return 1;
}
