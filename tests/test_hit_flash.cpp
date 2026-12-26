// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6 dcc cof picture
// test-sources: apps/d2d/render/draw_list.cpp apps/d2d/render/hit_flash.cpp apps/d2d/render/tile_blit.cpp
// test-includes: apps/d2d
// The 3D drivers' mark on a struck monster (apps/d2d/render/hit_flash.hpp): when it shows, its colour by the life left
// (FUN_0046ed50), and the shape a pixel wider all round at a quarter over what's there (FUN_0050b720).
#include "common.hpp"
#include "render/draw_list.hpp"
#include "render/hit_flash.hpp"

#include <dcc.hpp>
#include <palette.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <stdexcept>
#include <vector>

namespace {
void check(bool right, const char* what) { if (!right) throw std::runtime_error(what); }
}  // namespace

int main() try {
    using namespace d2d::client;
    check(hit_flashes("GH", 0) && hit_flashes("BL", 119), "a get-hit and a block");
    check(!hit_flashes("GH", 120) && !hit_flashes("A1", 0) && !hit_flashes("KB", 0), "three draws, and no other mode");

    constexpr FlashColour kGreen{ 0, 0xc0, 0 }, kYellow{ 0xe0, 0xe0, 0 }, kRed{ 0xe0, 0, 0 }, kBlue{ 0, 0, 0xc0 };
    check(life_tint(false, 66, 100) == kGreen && life_tint(false, 65, 100) == kYellow, "green down to 66 %");
    check(life_tint(false, 33, 100) == kYellow && life_tint(false, 32, 100) == kRed, "red from 32 %");
    check(life_tint(true, 1, 100) == kBlue && life_tint(false, 0, 0) == kGreen, "blue to talk to, green with no life of its own");

    std::array<d2d::palette::Rgba, 256> colours{};
    colours[9] = { 0xd8, 0, 0, 0xFF };
    const auto flash = flash_palette(d2d::palette::Palette(colours), kRed);
    check(flash[1].r == 0xd8 && flash[255].r == 0xd8 && flash[1].g == 0, "the palette's nearest, whatever the index");

    d2d::dcc::Frame frame;                                    // three solid pixels in a row, one see-through under the middle
    frame.width = 3; frame.height = 2;
    frame.box_left = -1; frame.box_top = -1;
    frame.pixels = { 5, 6, 7, 5, 0, 7 };
    DrawList list;
    list_hit_flash(list, frame, flash, 20, 10, 100);
    check(list.draws.size() == 1 && list.draws[0].left == 18 && list.draws[0].top == 8 && list.draws[0].width == 5 && list.draws[0].height == 4, "a pixel out on each side");
    std::vector<std::uint8_t> screen(std::size_t(kScreenWidth) * std::size_t(fb_height()) * 4, 100);
    paint(screen, list);
    const auto red_at = [&](int x, int y) { return int(screen[(std::size_t(y) * std::size_t(kScreenWidth) + std::size_t(x)) * 4]); };
    check(red_at(18, 8) == (100 * 191 + 0xd8 * 64) / 255 && red_at(22, 11) == red_at(18, 8), "a quarter of its colour, to the corners");
    check(red_at(17, 8) == 100 && red_at(23, 11) == 100 && red_at(20, 11) == 100, "nothing beyond it or through its hole");
    std::puts("OK: a struck monster's flash");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hit_flash: %s\n", error.what());
    return 1;
}
