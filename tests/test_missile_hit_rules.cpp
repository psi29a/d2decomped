// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A monster missile's server hit functions as rules (missile_hits.hpp), each case against
// game.exe's own run of it, tools/emu/monster_hits.py: hit 1's radius and its sink's rolls
// (FUN_005a9a70, FUN_0056ba90 -> FUN_0056b9c0), hit 31's leech (FUN_005abd70) and hit 55's
// mana drain (FUN_005acb60).
#include <missile_hits.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

namespace {

struct AreaCase { int row, hit_par1, skill, calc1, walked, radius; unsigned hit_flags, result_flags; };
struct SinkCase { int word, roll, uninterruptable, rolled, applied, struck_word; };
struct LeechCase { int rolled, life, max_life, collide_kill, ret, life_set; };
struct DrainCase { int player, mana, hit_par1, ret, mana_set; };

#include "monster_missile_hits_cases.inc"

}  // namespace

int main() try {
    int count = 0;
    for (const auto& want : kAreaCases) {
        const auto radius = area_hit_radius(want.hit_par1, want.skill >= 0, want.calc1);
        assert(radius.has_value() == (want.walked == 1));
        assert(!radius || *radius == want.radius);
        ++count;
    }
    for (const auto& want : kSinkCases) {
        assert(area_hit_rolls(want.word) == (want.rolled == 1));
        assert(area_hit_lands(want.word, want.roll != 0) == (want.applied == 1));
        ++count;
    }
    for (const auto& want : kLeechCases) {
        assert(leech_life(want.life, want.max_life, want.rolled) == want.life_set);
        assert(leech_return(want.collide_kill != 0) == want.ret);
        ++count;
    }
    for (const auto& want : kDrainCases) {
        const auto mana = inferno_mana(want.player != 0, want.mana, want.hit_par1);
        assert(mana.value_or(-1) == want.mana_set);
        assert(inferno_return(want.player != 0, want.mana, want.hit_par1) == want.ret);
        ++count;
    }
    std::printf("missile hit rules: %d cases match game.exe\n", count);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_hit_rules: %s\n", error.what());
    return 1;
}
