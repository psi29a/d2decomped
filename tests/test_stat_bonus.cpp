// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A weapon's StrBonus / DexBonus as the damage code reads it (FUN_00629860 / FUN_006298a0: Items +0x106 /
// +0x108, 100 when the column is 1). 1.14d's weapons.txt has no 1 and armor.txt no column (0), so only a
// mod's table tells the rule apart. Runs without game files.
#include <rules.hpp>

#include <cstdio>
#include <exception>

static_assert(d2d::rules::stat_bonus_percent(1) == 100);
static_assert(d2d::rules::stat_bonus_percent(0) == 0);
static_assert(d2d::rules::stat_bonus_percent(2) == 2);
static_assert(d2d::rules::stat_bonus_percent(100) == 100);
static_assert(d2d::rules::stat_bonus_percent(-1) == -1);

int main() try {
    std::puts("OK: a StrBonus or DexBonus of 1 reads as 100");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_stat_bonus: %s\n", error.what());
    return 1;
}
