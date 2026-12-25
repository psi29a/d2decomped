// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game dt1 palette font dc6
// test-sources: apps/d2d/common.cpp apps/d2d/render/canvas.cpp apps/d2d/render/draw_list.cpp
// test-includes: apps/d2d
// blit_at_anchor against game.exe's cel placement (FUN_006014c0,
// SRC/CelCmp.cpp): a cel's last row sits at y + offset_y, its first at
// y + offset_y - height + 1. Cases from tools/emu/cel_anchor.py.
#include "common.hpp"
#include "render/canvas.hpp"

#include <blend.hpp>
#include <dc6.hpp>
#include <palette.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    struct Case { int x, y, offset_x, offset_y, width, height, left, top, bottom; };
    constexpr Case cases[]{
#include "cel_anchor_cases.inc"
    };
    const std::vector<std::byte> pal_dat(256 * 3, std::byte{0xff});
    const d2d::palette::Palette pal{pal_dat};
    const int screen_w = int(d2d::client::kScreenWidth);
    for (const auto& sample : cases) {
        d2d::dc6::Frame frame;
        frame.width = std::uint32_t(sample.width);
        frame.height = std::uint32_t(sample.height);
        frame.offset_x = sample.offset_x;
        frame.offset_y = sample.offset_y;
        frame.pixels.assign(std::size_t(frame.width) * frame.height, 1);
        std::vector<std::uint8_t> framebuffer(std::size_t(screen_w) * d2d::client::kScreenHeight * 4, 0);
        d2d::client::blit_at_anchor(framebuffer, frame, pal, sample.x, sample.y);
        int left = 0, top = -1, bottom = -1;
        for (int row = 0; row < int(d2d::client::kScreenHeight); ++row)
            for (int column = 0; column < screen_w; ++column)
                if (framebuffer[(std::size_t(row) * std::size_t(screen_w) + std::size_t(column)) * 4 + 3] != 0) {
                    if (top < 0) { top = row; left = column; }
                    bottom = row;
                }
        assert(top == sample.top && bottom == sample.bottom);
        assert(top < 0 || left == sample.left);
    }

    // blit_half_at_anchor (draw mode 1): the same spot, half over the screen's colour, index 0 left as it is.
    d2d::dc6::Frame frame;
    frame.width = 2;
    frame.height = 3;
    frame.offset_x = 5;
    frame.offset_y = -4;
    frame.pixels = { 1, 0, 1, 1, 1, 1 };
    std::vector<std::uint8_t> framebuffer(std::size_t(screen_w) * d2d::client::kScreenHeight * 4, 0x40);
    d2d::client::blit_half_at_anchor(framebuffer, frame, pal, 100, 200);
    const auto half = d2d::palette::blend(d2d::palette::Blend::kAlpha50, { 0x40, 0x40, 0x40, 0xFF }, pal[1]);
    assert(half.r > 0x40 && half.r < pal[1].r);
    std::size_t mixed = 0;
    for (int row = 0; row < int(d2d::client::kScreenHeight); ++row)
        for (int column = 0; column < screen_w; ++column) {
            const auto* pixel = &framebuffer[(std::size_t(row) * std::size_t(screen_w) + std::size_t(column)) * 4];
            const bool drawn = row >= 194 && row <= 196 && (column == 105 || (column == 106 && row != 194));
            assert(pixel[0] == (drawn ? half.r : 0x40) && pixel[1] == (drawn ? half.g : 0x40) && pixel[2] == (drawn ? half.b : 0x40));
            mixed += drawn ? 1 : 0;
        }
    assert(mixed == 5);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
