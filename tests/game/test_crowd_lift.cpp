// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A step among units that share subtiles (Crowd::at with the mover itself): its own stamp comes off first, and with it
// the bit any other left under it (FUN_0064eda0 -> FUN_0064ec10), so a unit on the mover's own spot doesn't hold it.
// Against game.exe's answers (crowd_lift_cases.inc), or a file of more:
//   cd tools/emu && uv run python collisn_point.py shared 20000 1 > cases.txt; test_crowd_lift cases.txt
#include <ai/units.hpp>
#include <case_input.hpp>
#include <npc.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <istream>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;

int main(int argc, char** argv) try {
    std::stringstream cases;
    if (argc > 1) cases << std::ifstream(argv[1]).rdbuf();
    else cases <<
#include "crowd_lift_cases.inc"
        ;
    int run = 0, blocked = 0, shared = 0, wrong = 0;
    for (std::string line; std::getline(cases, line);) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        using d2d::test::read_in;
        std::istringstream words(line);
        int mask = 0, to_x = 0, to_y = 0, expected = 0, count = 0;
        if (!read_in(words, mask, 1, 0xffff) || !read_in(words, to_x, -1, 1) || !read_in(words, to_y, -1, 1) || !read_in(words, expected, 0, 1) || !read_in(words, count, 2, 4)) {
            std::printf("bad case: %s\n", line.c_str());
            return 1;
        }
        std::vector<UnitState> units(static_cast<std::size_t>(count));
        const auto centre = [](int subtile) { return Fine::centre(100 + subtile); };
        for (auto& unit : units) {
            int pattern = 0, x = 0, y = 0;
            if (!read_in(words, pattern, 1, 4) || !read_in(words, x, -2, 2) || !read_in(words, y, -2, 2)) { std::printf("bad case: %s\n", line.c_str()); return 1; }
            unit.x = centre(x); unit.y = centre(y);
            unit.shape = { std::uint8_t(pattern), std::uint8_t(pattern == 2 || pattern == 4 ? 3 : 1), std::uint16_t(mask) };
            shared += &unit != &units.front() && x == 0 && y == 0;
        }
        if (!(words >> std::ws).eof()) { std::printf("bad case: %s\n", line.c_str()); return 1; }
        Crowd crowd;
        for (const auto& unit : units) crowd.units.push_back(&unit);
        const bool held = crowd.at(centre(to_x), centre(to_y), &units.front());
        if (held != (expected != 0) && ++wrong <= 5) std::printf("differs (d2d %d): %s\n", int(held), line.c_str());
        ++run; blocked += expected;
    }
    std::printf("%d steps, %d blocked, %d units on the mover's own subtile, %d differ from game.exe\n", run, blocked, shared, wrong);
    return run < 400 || wrong ? 1 : 0;
} catch (const std::exception& error) {
    std::printf("test_crowd_lift: %s\n", error.what());
    return 1;
}
