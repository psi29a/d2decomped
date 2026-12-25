// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Coloured light against game.exe's own runs (light_colour_cases.inc, tools/emu/light_colour.py): an entry of the grid
// after a light is added to it, and the sky's colour by the time of day.
#include <light.hpp>
#include <light_colour.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <format>
#include <stdexcept>
#include <string>

namespace {

struct Entry { int light, red, green, blue; };
struct MixedCase { Entry before, added, after; };
struct SkyCase { int act, eclipse, phase, time, red, green, blue; };

#include "light_colour_cases.inc"

d2d::rules::LightColour colour_of(int red, int green, int blue) { return { std::uint8_t(red), std::uint8_t(green), std::uint8_t(blue) }; }

void check(bool right, const std::string& what) { if (!right) throw std::runtime_error(what); }

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& [before, added, after] : kMixed) {
        d2d::rules::LightGrid grid;
        grid.reset(24, 24, before.light);
        grid.take_colours(colour_of(before.red, before.green, before.blue));
        grid.add(80, 80, added.light, colour_of(added.red, added.green, added.blue));
        const auto entry = grid.entry_at(10, 10);
        check(grid.values[entry] == after.light && grid.colours[entry] == colour_of(after.red, after.green, after.blue), std::format("light {}", checked));
        ++checked;
    }
    for (const auto& sky : kSkies) {
        d2d::rules::Day day;
        day.phase = sky.phase;
        day.time = sky.time;
        day.eclipse = sky.eclipse != 0;
        const auto [red, green, blue] = day.colour(sky.act, 1);
        check(red == sky.red && green == sky.green && blue == sky.blue,
              std::format("act {} eclipse {} phase {} time {}: d2d {},{},{}, game.exe {},{},{}", sky.act, sky.eclipse, sky.phase, sky.time, red, green, blue, sky.red, sky.green, sky.blue));
        ++checked;
    }
    check(d2d::rules::Day{}.colour(4, 120) == colour_of(245, 240, 255), "Arreat's summit has its own");
    d2d::rules::LightGrid plain;
    plain.reset(24, 24, 10);
    plain.add(80, 80, 40, colour_of(1, 2, 3));
    check(plain.colours.empty() && plain.at(10, 10) == 50, "no colours unless asked for");
    std::printf("OK: %d coloured lights and skies as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_light_colour: %s\n", error.what());
    return 1;
}
