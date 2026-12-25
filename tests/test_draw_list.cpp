// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game palette font dc6
// test-sources: apps/d2d/render/draw_list.cpp
// test-includes: apps/d2d
// The draw list's CPU renderer: a whole list, drawn on several threads, gives the same
// picture as its draws one at a time and as each draw a band at a time; the slant of a unit's
// shadow; and what counts as reaching the screen.
#include "common.hpp"
#include "render/draw_list.hpp"

#include <blend.hpp>
#include <palette.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <random>
#include <vector>

using namespace d2d::client;
using d2d::palette::Palette;
using d2d::palette::Rgba;

namespace {

using Frame = std::vector<std::uint8_t>;

Frame blank_frame() { return Frame(std::size_t(kScreenWidth) * kScreenHeight * 4, 0xFF); }

Rgba pixel_at(const Frame& frame, int x, int y) {
    const auto* pixel = frame.data() + (std::size_t(y) * kScreenWidth + std::size_t(x)) * 4;
    return { pixel[0], pixel[1], pixel[2], pixel[3] };
}

}  // namespace

int main() try {
    std::mt19937 random(0x2d2d);
    const auto below = [&](int bound) { return int(random() % unsigned(bound)); };
    std::array<Palette, 32> levels;
    for (auto& level : levels) {
        std::array<Rgba, 256> colours{};
        for (auto& colour : colours) colour = { std::uint8_t(below(256)), std::uint8_t(below(256)), std::uint8_t(below(256)), 0xFF };
        level = Palette(colours);
    }
    std::vector<std::uint8_t> cel(std::size_t(160 * 128));
    for (auto& index : cel) index = below(4) ? std::uint8_t(below(256)) : std::uint8_t(0);

    DrawList list;
    list.holes.push_back({ { { 300, 200 }, { 500, 400 } }, 70 });
    for (int count = 0; count < 600; ++count) {
        Draw draw{ .pixels = cel.data(), .width = 1 + below(160), .height = 1 + below(128), .left = below(1000) - 100, .top = below(800) - 100, .palettes = levels.data() };
        if (below(4) == 0) draw.bottom = 1 + below(int(kScreenHeight));
        if (const int light = below(3); light == 1) {
            auto& floor = list.floor_lights.emplace_back();
            for (auto& block : floor.blocks) block = { below(2) == 0, below(32), below(256), below(256), below(256), below(256) };
            floor.y_shift = below(64);
            draw.floor_light = &floor;
        } else if (light == 2) {
            auto& wall = list.wall_lights.emplace_back();
            for (auto& at_edge : wall.lights) at_edge = below(256);
            draw.wall_light = &wall;
        }
        if (count % 150 > 100) {                                  // long opaque runs, then blends
            draw.mix = std::array{ Mix::table, Mix::hole, Mix::share }[std::size_t(below(3))];
            draw.blend = d2d::palette::Blend(below(6));
            draw.hole = &list.holes.front();
            draw.slanted = draw.mix == Mix::table && below(2) == 0;
        }
        list.draws.push_back(draw);
    }
    std::vector<std::byte> tables(d2d::palette::Pl2::kFileSize);
    for (auto& byte : tables) byte = std::byte(below(256));
    const d2d::palette::Pl2 pl2(tables);
    d2d::palette::Blender blender(pl2);
    for (auto* const installed : { static_cast<d2d::palette::Blender*>(nullptr), &blender }) {   // RGB, then the tables
        d2d::palette::installed_blender() = installed;
        auto whole = blank_frame(), single = blank_frame(), banded = blank_frame();
        paint(whole, list);
        for (const auto& draw : list.draws) {
            paint(single, draw);
            for (int begin = 0; begin < int(kScreenHeight); begin += 77) paint(banded, draw, { begin, begin + 77 });
        }
        assert(whole == single && whole == banded);
    }
    d2d::palette::installed_blender() = nullptr;

    // A 3 x 4 shadow: rows 3 and 1 of the picture, the second a row up and a pixel left.
    const std::array<std::uint8_t, 12> solid{ 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 0, 9 };
    Draw shadow{ .pixels = solid.data(), .width = 3, .height = 4, .left = 50, .top = 60, .palettes = levels.data(), .mix = Mix::table,
                 .blend = d2d::palette::Blend::kAlpha75, .slanted = true };
    auto ground = blank_frame();
    paint(ground, shadow);
    const auto dark = d2d::palette::blend(d2d::palette::Blend::kAlpha75, { 0xFF, 0xFF, 0xFF, 0xFF }, levels[0][0]);
    assert(pixel_at(ground, 50, 60) == dark && pixel_at(ground, 51, 60).r == 0xFF && pixel_at(ground, 52, 60) == dark);
    assert(pixel_at(ground, 49, 59) == dark && pixel_at(ground, 51, 59) == dark && pixel_at(ground, 52, 59).r == 0xFF);

    // Only its one see-through pixel is left on the screen, or its row is past the draw's last one.
    const std::array<std::uint8_t, 2> half{ 5, 0 };
    const auto reaches = [&](int left, int top, int bottom) {
        return reaches_screen({ .pixels = half.data(), .width = 2, .height = 1, .left = left, .top = top, .bottom = bottom }, int(kScreenWidth));
    };
    assert(reaches(0, 0, 600) && !reaches(-1, 0, 600) && reaches(int(kScreenWidth) - 1, 0, 600) && !reaches(0, 550, 550) && !reaches(0, int(kScreenHeight), 9999));
    std::puts("OK: the draw list paints as its draws do");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_draw_list: %s\n", error.what());
    return 1;
}
