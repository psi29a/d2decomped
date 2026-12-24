// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// The line round a pad's foe (apps/d2d/render/outline.hpp): one pixel touching the shape all round, holes too, and a dark one beyond.
#include "render/outline.hpp"

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <vector>

int main() try {
    constexpr int kSide = 7;
    constexpr std::string_view kShape = "......."
                                        "......."
                                        "..#...."
                                        "..#...."
                                        "......."
                                        "......."
                                        ".......";
    constexpr std::string_view kWanted = "..2...."
                                         ".212..."
                                         "21012.."
                                         "21012.."
                                         ".212..."
                                         "..2...."
                                         ".......";
    std::vector<std::uint8_t> mask;
    for (const char cell : kShape) mask.push_back(cell == '#' ? 1 : 0);
    const auto places = d2d::client::outline_of(mask, kSide, kSide);
    for (std::size_t at = 0; at < places.size(); ++at) assert(places[at] == (kWanted[at] == '.' ? 0 : kWanted[at] - '0'));
    assert(d2d::client::outline_of({}, 0, 0).empty());
    const std::vector<std::uint8_t> whole(9, 1);                 // no room round it: nothing drawn, nothing read outside
    const auto none = d2d::client::outline_of(whole, 3, 3);
    assert(std::ranges::all_of(none, [](std::uint8_t place) { return place == 0; }));
    std::puts("OK: the line round a shape");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_outline: %s\n", error.what());
    return 1;
}
