// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The gear's strength and dexterity in a fighter: FUN_0057b420 (the damage's
// StrBonus / DexBonus), FUN_00622560 (attack rating) and FUN_00622720 (block)
// read the unit's totals through FUN_00625480, its own points and every
// list's, so make_fighter adds the summed stats' 0 / 2 to the saved ones.

#include <combat.hpp>
#include <d2s_items.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using namespace d2d::rules;
    Tables tables;
    tables.item_base["hax"] = { .mindam = 3, .maxdam = 6, .str_bonus = 100, .dex_bonus = 50 };
    tables.item_base["buc"] = { .block = 60 };
    d2d::d2s::Item hax;
    hax.code = "hax";
    d2d::d2s::Item buc;
    buc.code = "buc";
    d2d::d2s::Stats stats;
    stats.values[d2d::d2s::kStr] = 20;
    stats.values[d2d::d2s::kDex] = 20;
    stats.values[d2d::d2s::kLevel] = 10;
    const StatSum none{};
    const Fighter own = make_fighter(tables, &hax, &buc, none, none, stats, { .to_hit = 15, .block = 25 }, 0, {});
    StatSum gear{};
    gear[d2d::d2s::kStr] = 30;
    gear[d2d::d2s::kDex] = 40;
    const Fighter geared = make_fighter(tables, &hax, &buc, gear, none, stats, { .to_hit = 15, .block = 25 }, 0, {});
    // Damage: 20 x 100 / 100 + 20 x 50 / 100 = +30 %, with the gear 50 + 30 = +80 %.
    assert(own.phys_pct == 30 && geared.phys_pct == 80);
    assert(own.min == 3 && own.max == 7 && geared.min == 5 && geared.max == 10);   // 3-6 x 1.3, x 1.8
    // Attack rating: (dex - 7) x 5 + ToHitFactor, 40 dexterity more is 200 more.
    assert(own.ar_base == 20 * 5 - 35 + 15 && geared.ar_base == own.ar_base + 200);
    // Block: (60 + 25) x (dex - 15) / (clvl x 2): 85 x 5 / 20, then 85 x 45 / 20 capped at 75.
    assert(own.block == 85 * 5 / 20 && geared.block == 75);
    // The gear's points are the only ones when the save's are 0.
    d2d::d2s::Stats bare;
    bare.values[d2d::d2s::kLevel] = 1;
    const Fighter gear_only = make_fighter(tables, &hax, nullptr, gear, none, bare, {}, 0, {});
    assert(gear_only.phys_pct == 30 + 40 / 2);
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gear_attributes: %s\n", error.what());
    return 1;
}
