// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// MonStats Crit (FUN_005a5560): tests/monster_crit_cases.inc has game.exe's
// rolls (tools/emu/monster_crit.py). One that lands doubles the record's
// damage before the struck unit's reductions, and its draw is the last.
#include <combat/combat.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

namespace {
struct Case { int crit; std::uint32_t low, high, low_after, high_after; bool hit; };
const Case kCases[] = {
#include "monster_crit_cases.inc"
};

int failures = 0;
void check(bool passed, const char* what) {
    if (!passed) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}

Rng seeded(std::uint32_t low, std::uint32_t high) {
    Rng seed{ low };
    seed.high = high;
    return seed;
}
}  // namespace

int main() try {
    for (const auto& expected : kCases) {
        auto seed = seeded(expected.low, expected.high);
        const bool hit = monster_crit(expected.crit, seed);
        check(hit == expected.hit && seed.low == expected.low_after && seed.high == expected.high_after, "a roll differs from game.exe's");
    }

    MonStats attacker;
    attacker.level = 20; attacker.a1_min = 10; attacker.a1_max = 30;
    attacker.elements[0] = { .type = 0, .pct = 100, .min = 6, .max = 12, .dur = 0, .mode = "A1" };
    attacker.poison_min = 100; attacker.poison_max = 200; attacker.poison_len = 50;
    Fighter defender;
    for (std::uint32_t start = 1; start < 40; ++start) {
        Rng plain_seed{ start }, crit_seed{ start };
        const auto plain = monster_blow(defender, 20, Motion::standing, attacker, false, plain_seed, false, true);
        attacker.crit = 100;
        const auto doubled = monster_blow(defender, 20, Motion::standing, attacker, false, crit_seed, false, true);
        attacker.crit = 0;
        check(doubled.raw == plain.raw * 2 && doubled.element_raw[0] == plain.element_raw[0] * 2 && doubled.poison == plain.poison * 2, "a critical hit isn't twice the plain one");
        plain_seed.next();
        check(plain_seed.low == crit_seed.low && plain_seed.high == crit_seed.high, "the critical hit's draw isn't one, the last");
    }

    // A pet's swing: the same on its target's side of the pair.
    auto pet = simple_fighter(10, 30, 1000);
    Target target;
    target.level = 1; target.hit_points = 100000;
    Rng plain_seed{ 7 }, crit_seed{ 7 };
    const auto plain = player_blow(pet, target, 99, plain_seed);
    pet.monster_crit = 100;
    const auto doubled = player_blow(pet, target, 99, crit_seed);
    check(plain.hit && doubled.phys_fine == plain.phys_fine * 2, "a pet's critical hit isn't twice the plain one");
    check(!plain.monster_crit && doubled.monster_crit, "the doubled record isn't marked");
    // The critical hit's roll is the record's, before the strike hooks: the wearer's Crushing Blow draws after it.
    int apart = 0;
    for (std::uint32_t start = 1; start <= 200; ++start) {
        auto hireling = simple_fighter(10, 30, 100000);
        Rng record{ start }, whole{ start };
        const auto bare = player_blow(hireling, target, 99, record);
        if (!bare.hit) continue;
        Rng hooks_first = record;
        hireling.monster_crit = 50; hireling.crushing = 50;
        const auto blow = player_blow(hireling, target, 99, whole);
        const bool crit = record.next() % 100u < 50u, crush = record.next() % 100u < 50u;
        check(blow.monster_crit == crit && blow.crushing == crush, "the hook drew before the critical hit's roll");
        check(whole.low == record.low && whole.high == record.high, "the critical hit and the hook aren't one draw each");
        apart += (hooks_first.next() % 100u < 50u) != crush;
    }
    check(apart > 0, "no seed tells the two orders apart");
    if (failures) return 1;
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
