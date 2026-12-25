// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game palette font dc6
// test-sources: apps/d2d/render/draw_list.cpp
// test-includes: apps/d2d
// The line round a pad's foe (apps/d2d/render/outline.hpp): one pixel touching the shape all round, holes too, and a dark one beyond.
#include "common.hpp"
#include "render/draw_list.hpp"
#include "render/outline.hpp"

#include <palette.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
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
    // d2d's own mark: its line, its black, and a shade that keeps a third of what's under it.
    using namespace d2d::client;
    using d2d::palette::Rgba;
    DrawList marks;
    list_mark(marks, { 0, kMarkLine, kMarkShade, kMarkBlack }, 2, 70, 80, { 255, 72, 48, 0xFF });
    list_mark(marks, {}, 0, 0, 0, {});
    std::vector<std::uint8_t> marked(std::size_t(kScreenWidth) * kScreenHeight * 4, 0xFF);
    paint(marked, marks);
    const auto pixel_at = [&](int x, int y) {
        const auto* pixel = marked.data() + (std::size_t(y) * kScreenWidth + std::size_t(x)) * 4;
        return Rgba{ pixel[0], pixel[1], pixel[2], pixel[3] };
    };
    assert(pixel_at(70, 80).g == 0xFF && pixel_at(71, 80) == (Rgba{ 255, 72, 48, 0xFF }));
    assert(pixel_at(70, 81) == (Rgba{ 85, 85, 85, 0xFF }) && pixel_at(71, 81) == (Rgba{ 0, 0, 0, 0xFF }));
    std::puts("OK: the line round a shape");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_outline: %s\n", error.what());
    return 1;
}
