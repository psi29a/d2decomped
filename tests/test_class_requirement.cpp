// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The class an item asks for is its own type's (FUN_0062eaf0 -> FUN_0062c0b0: ItemTypes +0x21, the Class
// column, 7 = none for anything past 6), not its equivalents'. 1.14d has no type whose class comes only
// from an equivalent, so only a mod's table tells the two apart. Runs without game files.
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <cassert>
#include <cstdio>
#include <exception>

int main() try {
    d2d::rules::Tables tables;
    tables.types["wand"] = { .cls = "nec" };
    tables.types["mwnd"] = { .equiv = { "wand", "" } };    // a mod's: no class of its own
    tables.types["odd"] = { .cls = "xyz" };                // a class code no player has
    tables.item_info["wnd"] = { .type = "wand", .kind = 2 };
    tables.item_info["mwd"] = { .type = "mwnd", .kind = 2 };
    tables.item_info["odd"] = { .type = "odd", .kind = 2 };
    const auto item = [](const char* code) { d2d::d2s::Item made; made.code = code; return made; };
    const d2d::rules::Wearer necromancer{ .cls = d2d::d2s::kNecromancer, .str = 10, .dex = 10 };
    const d2d::rules::Wearer barbarian{ .cls = d2d::d2s::kBarbarian, .str = 10, .dex = 10 };
    assert(d2d::rules::meets_requirements(tables, item("wnd"), necromancer));
    assert(!d2d::rules::meets_requirements(tables, item("wnd"), barbarian));
    assert(d2d::rules::meets_requirements(tables, item("mwd"), barbarian));   // the equivalent's class doesn't count
    assert(d2d::rules::meets_requirements(tables, item("odd"), barbarian));   // past 6: none
    assert(d2d::rules::type_class(tables, "wand") == d2d::d2s::kNecromancer);   // the tooltip's class line reads the same
    assert(d2d::rules::type_class(tables, "mwnd") == d2d::rules::kNoClass);
    assert(d2d::rules::type_class(tables, "odd") == d2d::rules::kNoClass);
    assert(d2d::rules::type_class(tables, "none") == d2d::rules::kNoClass);
    std::puts("OK: an item's class requirement is its own type's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_class_requirement: %s\n", error.what());
    return 1;
}
