// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The light a started skill's cltmissile puts on its caster (FUN_004c5680): Fight::light_cast against
// game.exe's own run of it, tools/emu/cast_light.py, over every Light byte.

#include <ai/units.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <iterator>

namespace {

struct Case { int light, red, green, blue, made, radius_now, radius, lit_red, lit_green, lit_blue; };

#include "../cast_light_cases.inc"

}  // namespace

/// Every Light byte of the .inc against light_cast.
int main() try {
    d2d::test::TestData test;
    auto& skill = test.skill(36, "Fire Bolt");
    skill.clt_missile = "firebolt";
    auto& missile = test.data.missiles["firebolt"];
    d2d::game::World world(&test.data, -1, -1);
    for (const auto& want : kCases) {
        missile.light = want.light;
        missile.light_colour = { std::uint8_t(want.red), std::uint8_t(want.green), std::uint8_t(want.blue) };
        d2d::game::UnitState unit;
        world.fight.light_cast(unit, skill);
        const bool lit = unit.cast_light > 0;
        const bool same = lit == (want.made != 0) && unit.cast_light == want.radius
            && (!lit || (unit.cast_colour.red == want.lit_red && unit.cast_colour.green == want.lit_green && unit.cast_colour.blue == want.lit_blue));
        if (!same) {
            std::fprintf(stderr, "test_cast_light: Light %d: d2d radius %d, game.exe %d (made %d)\n", want.light, unit.cast_light, want.radius, want.made);
            return EXIT_FAILURE;
        }
    }
    std::printf("cast light: %zu missile rows match game.exe\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cast_light: %s\n", error.what());
    return 1;
}
