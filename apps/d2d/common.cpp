// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for common.hpp: sprite blits, the test pattern.
#include "common.hpp"

#include "render/canvas.hpp"
#include "render/draw_list.hpp"

#include <dc6.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::client {

// game.exe's cel rows (FUN_00606d40, clipped to the columns between two edges FUN_00606da0): a literal run's
// bytes as they are, a skip's none. game.exe writes a 0 in a literal run, here it's see-through: no 1.14d DC6 has one.
void blit_sprite(const Canvas& framebuffer,
                 const d2d::dc6::Frame& frame,
                 const d2d::palette::Palette& pal,
                 int dst_x, int dst_y, int shade) {
    if (shade == 256) { framebuffer.picture(frame, pal, dst_x, dst_y); return; }
    std::array<d2d::palette::Rgba, 256> shaded{};
    const auto part = [shade](std::uint8_t channel) { return std::uint8_t(std::min(255, channel * shade / 256)); };
    for (std::size_t index = 0; index < shaded.size(); ++index) {
        const auto colour = pal[std::uint8_t(index)];
        shaded[index] = { part(colour.r), part(colour.g), part(colour.b), colour.a };
    }
    framebuffer.picture(frame, d2d::palette::Palette(shaded), dst_x, dst_y);
}

void blit_at_anchor(const Canvas& framebuffer,
                    const d2d::dc6::Frame& frame,
                    const d2d::palette::Palette& pal,
                    int anchor_x, int anchor_y) {
    const int x = anchor_x + frame.offset_x;
    const int y = anchor_y + frame.offset_y - int(frame.height) + 1;
    blit_sprite(framebuffer, frame, pal, x, y);
}

// The blend rows (FUN_00608110, clipped FUN_006082e0): table[screen * 256 + sprite].
void blit_half_at_anchor(const Canvas& framebuffer,
                         const d2d::dc6::Frame& frame,
                         const d2d::palette::Palette& pal,
                         int anchor_x, int anchor_y) {
    framebuffer.picture(frame, pal, anchor_x + frame.offset_x, anchor_y + frame.offset_y - int(frame.height) + 1, d2d::palette::Blend::kAlpha50);
}

void blit_additive(const Canvas& framebuffer,
                   const d2d::dc6::Frame& frame,
                   const d2d::palette::Palette& pal,
                   int anchor_x, int anchor_y) {
    framebuffer.picture(frame, pal, anchor_x + frame.offset_x, anchor_y + frame.offset_y - int(frame.height) + 1, Share{});
}

void paint_test_pattern(std::vector<std::uint8_t>& framebuffer) {
    // Diagonal gradient — a visually distinctive canary when no MPQ loads.
    const auto screen_w = std::uint32_t(fb_width(framebuffer));
    const auto screen_h = std::uint32_t(fb_height());
    for (std::uint32_t y = 0; y < screen_h; ++y) {
        for (std::uint32_t x = 0; x < screen_w; ++x) {
            auto* pixel = &framebuffer[(y * screen_w + x) * 4];
            pixel[0] = std::uint8_t(x);
            pixel[1] = std::uint8_t(y);
            pixel[2] = std::uint8_t((x + y) / 2);
            pixel[3] = 0xFF;
        }
    }
}

void blit_dc6_grid(const Canvas& framebuffer,   // 0x4fd1f0
                   const d2d::dc6::Sprite& spr,
                   const d2d::palette::Palette& pal,
                   int origin_x, int origin_y,
                   int tiles_across) {
    const auto per_dir = spr.frames_per_direction();
    int cell_y = origin_y;
    int cell_x = origin_x;
    int row_h = 0;
    for (int i = 0; i < int(per_dir); ++i) {
        const auto& frame = spr.frame(0, i);
        blit_sprite(framebuffer, frame, pal, cell_x, cell_y);
        cell_x += int(frame.width);
        if (int(frame.height) > row_h) row_h = int(frame.height);
        if ((i + 1) % tiles_across == 0) {
            cell_x  = origin_x;
            cell_y += row_h;
            row_h = 0;
        }
    }
}

d2d::palette::Palette tinted(const d2d::palette::Palette& base, std::uint8_t red, std::uint8_t green, std::uint8_t blue) {
    std::array<d2d::palette::Rgba, 256> entries{};
    for (std::size_t i = 0; i < entries.size(); ++i) {
        const auto colour = base.entries()[i];
        const int bright = std::min(255, (colour.r * 3 + colour.g * 5 + colour.b * 2) / 10 * 3 / 2);
        entries[i] = { std::uint8_t(red * bright / 255), std::uint8_t(green * bright / 255), std::uint8_t(blue * bright / 255), colour.a };
    }
    return d2d::palette::Palette(entries);
}

}  // namespace d2d::client
