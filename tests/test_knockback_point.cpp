// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A knockback's end point before its straight line (FUN_0067a000, path
// type 8) against stock 1.14d's own, run by tools/emu/knockback_point.py:
// rules::knockback_point. No game data needed at runtime. With a file
// argument (knockback_point.py's `gen` cases) it prints each line with
// d2d's answer instead, to diff with the oracle's `game` output.
#include <case_input.hpp>
#include <monsters.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>

namespace {

struct Case { int x, y, from_x, from_y, dist; };
struct Answer {
    int x, y;
    friend bool operator==(const Answer&, const Answer&) = default;
};
struct Row { Case in; Answer out; };

constexpr Row kRows[] = {
#include "knockback_point_cases.inc"
};

Answer answer(const Case& row) {
    const auto [end_x, end_y] = d2d::rules::knockback_point(row.x, row.y, row.from_x, row.from_y, row.dist);
    return { end_x, end_y };
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) {
            std::fprintf(stderr, "test_knockback_point: cannot open %s\n", argv[1]);
            return 1;
        }
        std::string line;
        while (std::getline(input, line)) {
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            // knockback_point.py's `gen` ranges: 16-bit subtiles, the attacker
            // up to 40000 off either way, a length byte. Else the line throws.
            std::istringstream fields(line);
            Case row{};
            using d2d::test::read_in;
            if (!read_in(fields, row.x, 0, 0xffff) || !read_in(fields, row.y, 0, 0xffff) || !read_in(fields, row.from_x, -0x10000, 0x1ffff)
                || !read_in(fields, row.from_y, -0x10000, 0x1ffff) || !read_in(fields, row.dist, 0, 0xff))
                throw std::invalid_argument("a malformed case line: " + line);
            const auto [end_x, end_y] = answer(row);
            std::printf("%d %d %d %d %d %d %d\n", row.x, row.y, row.from_x, row.from_y, row.dist, end_x, end_y);
        }
        return 0;
    }
    int failed = 0;
    for (const auto& row : kRows)
        if (answer(row.in) != row.out) {
            std::fprintf(stderr, "x %d y %d from %d %d dist %d: d2d %d %d, game.exe %d %d\n", row.in.x, row.in.y, row.in.from_x, row.in.from_y, row.in.dist,
                         answer(row.in).x, answer(row.in).y, row.out.x, row.out.y);
            ++failed;
        }
    assert(failed == 0);

    // The cut (FUN_00679720): a wall 2 subtiles on stops the knockback at the subtile before it.
    std::pair<int, int> end = d2d::rules::knockback_point(100, 100, 99, 100, 5);
    assert((end == std::pair{ 103, 100 }));
    const bool clear = d2d::rules::straight_line(100, 100, end, [](int at_x, int) { return at_x == 102; });
    assert(!clear && (end == std::pair{ 101, 100 }));
    std::printf("test_knockback_point: %zu game.exe cases match\n", std::size(kRows));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_knockback_point: %s\n", error.what());
    return 1;
}
