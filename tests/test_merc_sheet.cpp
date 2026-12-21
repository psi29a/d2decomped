// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Hireling screen's value colours (FUN_0048a990, rules/ui/merc_sheet.hpp).
#include <combat.hpp>
#include <merc_sheet.hpp>
#include <skills.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    using namespace d2d::rules;
    StatSum gear{};
    MercSheetUnit unit{ .gear = &gear, .res = { 10, 20, 30, 40 }, .max_life = 100, .base_life = 100 };

    // Bare: every value white.
    for (const int colour : merc_sheet_colours(unit)) assert(colour == 0);

    // Gear: strength blue, dexterity red; a weapon's mindam and an armor's
    // defense count over the base; more life than its stat 7 is blue.
    gear[0] = 5; gear[2] = -3;
    unit.weapon_min = 2; unit.armor_defense = 12; unit.max_life = 120;
    auto colour = merc_sheet_colours(unit);
    assert(colour[3] == 3 && colour[4] == 1 && colour[5] == 3 && colour[6] == 3 && colour[11] == 3);
    assert(colour[0] == 0 && colour[1] == 0 && colour[2] == 0);

    // Damage: a negative % red, then the last element pair set wins
    // (lightning's colour 9 over fire), then poison green.
    gear[25] = -10;
    assert(merc_sheet_colours(unit)[5] == 1);
    gear[48] = 1; gear[51] = 4;
    assert(merc_sheet_colours(unit)[5] == 9);
    gear[57] = 1;
    assert(merc_sheet_colours(unit)[5] == 2);

    // Resistances, shown as fire, cold, lightning, poison: a gear bonus
    // blue, the red state over the blue one, gold at the cap (75 + max, at
    // most 95), red below 0.
    gear[39] = 10;                                    // fire +10
    unit.blue = kPanelCold; unit.red = kPanelCold;
    unit.res = { 80, -5, 30, 75 };                    // fire, lightning, cold, poison
    gear[40] = 10;                                    // fire's cap 85: 80 is under it
    colour = merc_sheet_colours(unit);
    assert(colour[7] == 3);                           // fire: the gear's bonus
    assert(colour[8] == 1);                           // cold: its red state
    assert(colour[9] == 1);                           // lightning: below 0
    assert(colour[10] == 4);                          // poison: at its cap
    gear[40] = 50;                                    // a cap past 95 stops there
    unit.res[0] = 95;
    assert(merc_sheet_colours(unit)[7] == 4);

    // An armblue state makes the defense blue even below its base.
    unit.armor_defense = 0; gear[31] = -4;
    assert(merc_sheet_colours(unit)[6] == 1);
    unit.blue = kPanelDefense;
    assert(merc_sheet_colours(unit)[6] == 3);
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_sheet: %s\n", error.what());
    return 1;
}
