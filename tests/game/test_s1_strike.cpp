// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Fire Hit's and Jab's hit (FUN_005cae40, FUN_005db2d0): the swing's S1
// damage and elements, plus the skill's to-hit (FUN_006449f0) as points.
// Fire Hit's row: ToHit 20, LevToHit 10, srvstfunc 42. The rating of its
// roll: Fire Hit rolls (FUN_0057ec10 at 0x5caed3) before it puts the S1
// overlay on (0x5caf08, only on a hit), so its first roll uses A1's rating
// and a roll after a hit of the same swing S1's (the Sand Raiders' flurry,
// seq_sandraiderflurry, runs the start function again at each event row).
// Jab (srvdofunc 7) overlays first, so S1's rating on every roll.

#include <ai.hpp>
#include <monsters.hpp>
#include <skills.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;

namespace {
d2d::rules::MonStats base_stats() {
    d2d::rules::MonStats stats;
    stats.a1_min = 1; stats.a1_max = 2; stats.s1_min = 8; stats.s1_max = 12; stats.to_hit = 50; stats.to_hit_s1 = 90;
    stats.elements[0] = { 0, 100, 3, 4, 0, "S1" };
    stats.elements[1] = { 1, 100, 3, 4, 0, "A1" };
    return stats;
}

// The ratings of a swing of `events` rolls whose rolls hit as `pattern` says (bit k = roll k), the flag kept as ai.cpp keeps it.
std::vector<int> swing(const d2d::rules::SkillTables& tables, const d2d::rules::Skill& skill, int events, unsigned pattern) {
    std::vector<int> ratings;
    bool landed = false;
    for (int k = 0; k < events; ++k) {
        auto stats = base_stats();
        s1_strike(stats, tables, skill, 4, landed);
        ratings.push_back(stats.to_hit);
        if ((pattern >> k) & 1) landed = true;
    }
    return ratings;
}
}  // namespace

int main() try {
    const d2d::rules::SkillTables tables;
    d2d::rules::Skill fire_hit;
    fire_hit.tohit = 20; fire_hit.levtohit = 10; fire_hit.srvstfunc = d2d::rules::ServerStartFunction::kFireHit;
    const int bonus = 20 + 3 * 10, a1_rating = 50 + bonus, s1_rating = 90 + bonus;

    // Damage and elements are S1's whatever the rating.
    auto stats = base_stats();
    s1_strike(stats, tables, fire_hit, 4, false);
    assert(stats.a1_min == 8 && stats.a1_max == 12 && stats.to_hit == a1_rating);
    assert(stats.elements[0].mode == "A1" && stats.elements[1].mode.empty());
    stats = base_stats();
    s1_strike(stats, tables, fire_hit, 4, true);
    assert(stats.a1_min == 8 && stats.a1_max == 12 && stats.to_hit == s1_rating);

    // Rows with one event row (Sand Raiders 1 to 5): the only applied roll is the first, A1's.
    for (const unsigned pattern : { 0u, 1u }) {
        const auto got = swing(tables, fire_hit, 1, pattern);
        assert((got == std::vector<int>{ a1_rating }));
    }
    // The flurry (Sand Raiders 6 to 10, three event rows): A1's until a roll of the swing has hit, then S1's.
    for (unsigned pattern = 0; pattern < 8; ++pattern) {
        const auto got = swing(tables, fire_hit, 3, pattern);
        const std::vector<int> want = { a1_rating, pattern & 1 ? s1_rating : a1_rating, (pattern & 3) ? s1_rating : a1_rating };
        assert(got == want);
    }

    // Jab: S1's rating on every roll, the flag or not.
    d2d::rules::Skill jab = fire_hit;
    jab.srvstfunc = d2d::rules::ServerStartFunction::kNone;
    jab.srvdofunc = d2d::rules::ServerDoFunction::kJab;
    for (const bool landed : { false, true }) {
        stats = base_stats();
        s1_strike(stats, tables, jab, 4, landed);
        assert(stats.to_hit == s1_rating);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_s1_strike: %s\n", error.what());
    return 1;
}
