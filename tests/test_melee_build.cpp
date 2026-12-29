// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A melee blow's physical as it is built (FUN_0057b420): rules::melee_physical against game.exe's own run of it
// (tools/emu/melee_build.py inc writes the cases), then player_blow: what armor gives in stats 17 / 18 counts, on a
// weapon's blow and on Smite.
#include <combat.hpp>
#include <rules.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::rules;

namespace {

// One fixture row: Smite's (1) or the weapon's, min and max, the unit's stat 111, the record's %, stats 25 / 18 / 17,
// strength, dexterity and the weapon's bonus for each, the mastery, game.exe's min and max in 256ths.
struct Case { int given, low, high, s111, ed_pct, s25, s18, s17, strength, dexterity, str_bonus, dex_bonus, mastery, min, max; };

// The fixture's cases through melee_physical.
int fixture_differ() {
    static const Case cases[]{
#include "melee_build_cases.inc"
    };
    int differ = 0;
    for (const auto& sample : cases) {
        const std::int64_t percent = std::int64_t(sample.ed_pct) + sample.s25 + sample.strength * sample.str_bonus / 100
                                     + sample.dexterity * sample.dex_bonus / 100 + sample.mastery;
        const auto [min, max] = melee_physical((sample.low + sample.s111) * 256, (sample.high + sample.s111) * 256, percent, sample.s18, sample.s17);
        if ((min != sample.min || std::max(min, max) != sample.max) && ++differ <= 10)
            std::printf("differ: %d-%d, 18 %d 17 %d: game.exe %d-%d, d2d %lld-%lld\n", sample.low, sample.high, sample.s18, sample.s17,
                        sample.min, sample.max, static_cast<long long>(min), static_cast<long long>(max));
    }
    std::printf("%zu cases, %d differ\n", sizeof(cases) / sizeof(cases[0]), differ);
    return differ;
}

// player_blow's physical: the first blow that lands, on the same draws each time.
int blow_phys(const Fighter& fighter, const Swing& swing) {
    const Target zombie{ .hit_points = 400, .max_hp = 400, .armor_class = 1, .level = 1 };
    Rng roll{ 3 };
    auto landed = player_blow(fighter, zombie, 2, roll, swing);
    for (int tries = 0; tries < 20 && !landed.hit; ++tries) landed = player_blow(fighter, zombie, 2, roll, swing);
    assert(landed.hit);
    return landed.phys;
}

}  // namespace

int main() try {
    assert(fixture_differ() == 0);
    auto sword = simple_fighter(10, 10, 1000000);
    sword.smite_lo = sword.smite_hi = 10;
    assert(blow_phys(sword, {}) == 10);
    const int bare_smite = blow_phys(sword, { .smite = true });
    sword.unit_min_pct = sword.unit_max_pct = 300;   // Fortitude in armor
    assert(blow_phys(sword, {}) == 40);
    assert(blow_phys(sword, { .smite = true }) >= bare_smite * 4);
    std::puts("OK: a melee blow's physical with the armor's enhanced damage (FUN_0057b420)");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
