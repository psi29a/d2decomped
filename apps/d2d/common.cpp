// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for common.hpp: sprite blits, the test pattern.
#include "common.hpp"

#include <blend.hpp>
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
void blit_sprite(std::vector<std::uint8_t>& framebuffer,
                 const d2d::dc6::Frame& frame,
                 const d2d::palette::Palette& pal,
                 int dst_x, int dst_y, int shade) {
    const int screen_w = fb_width(framebuffer);
    for (std::uint32_t y = 0; y < frame.height; ++y) {
        const int dy = dst_y + int(y);
        if (dy < 0 || dy >= fb_height()) continue;
        for (std::uint32_t x = 0; x < frame.width; ++x) {
            const int dx = dst_x + int(x);
            if (dx < 0 || dx >= screen_w) continue;
            const auto idx = frame.pixels[y * frame.width + x];
            if (idx == 0) continue;
            const auto colour = pal[idx];
            auto* pixel = &framebuffer[(std::size_t(dy) * std::size_t(screen_w) + std::size_t(dx)) * 4];
            if (shade == 256) { pixel[0] = colour.r; pixel[1] = colour.g; pixel[2] = colour.b; }
            else {
                pixel[0] = std::uint8_t(std::min(255, colour.r * shade / 256));
                pixel[1] = std::uint8_t(std::min(255, colour.g * shade / 256));
                pixel[2] = std::uint8_t(std::min(255, colour.b * shade / 256));
            }
            pixel[3] = colour.a;
        }
    }
}

void blit_at_anchor(std::vector<std::uint8_t>& framebuffer,
                    const d2d::dc6::Frame& frame,
                    const d2d::palette::Palette& pal,
                    int anchor_x, int anchor_y) {
    const int x = anchor_x + frame.offset_x;
    const int y = anchor_y + frame.offset_y - int(frame.height) + 1;
    blit_sprite(framebuffer, frame, pal, x, y);
}

// The blend rows (FUN_00608110, clipped FUN_006082e0): table[screen * 256 + sprite].
void blit_half_at_anchor(std::vector<std::uint8_t>& framebuffer,
                         const d2d::dc6::Frame& frame,
                         const d2d::palette::Palette& pal,
                         int anchor_x, int anchor_y) {
    const int left = anchor_x + frame.offset_x;
    const int top = anchor_y + frame.offset_y - int(frame.height) + 1;
    const int screen_w = fb_width(framebuffer);
    for (int row = 0; row < int(frame.height); ++row)
        for (int column = 0; column < int(frame.width); ++column) {
            const int pixel_x = left + column, pixel_y = top + row;
            const auto index = frame.pixels[std::size_t(row) * frame.width + std::size_t(column)];
            if (index == 0 || pixel_x < 0 || pixel_x >= screen_w || pixel_y < 0 || pixel_y >= fb_height()) continue;
            auto* pixel = &framebuffer[(std::size_t(pixel_y) * std::size_t(screen_w) + std::size_t(pixel_x)) * 4];
            const auto mixed = d2d::palette::blend(d2d::palette::Blend::kAlpha50, { pixel[0], pixel[1], pixel[2], 0xFF }, pal[index]);
            pixel[0] = mixed.r; pixel[1] = mixed.g; pixel[2] = mixed.b;
        }
}

void blit_additive(std::vector<std::uint8_t>& framebuffer,
                   const d2d::dc6::Frame& frame,
                   const d2d::palette::Palette& pal,
                   const d2d::palette::Pl2* pl2,
                   int anchor_x, int anchor_y) {
    const int dst_x = anchor_x + frame.offset_x;
    const int dst_y = anchor_y + frame.offset_y - int(frame.height) + 1;
    const int screen_w = fb_width(framebuffer);
    for (std::uint32_t y = 0; y < frame.height; ++y) {
        const int pixel_y = dst_y + int(y);
        if (pixel_y < 0 || pixel_y >= fb_height()) continue;
        for (std::uint32_t x = 0; x < frame.width; ++x) {
            const int pixel_x = dst_x + int(x);
            if (pixel_x < 0 || pixel_x >= screen_w) continue;
            const auto idx = frame.pixels[y * frame.width + x];
            if (idx == 0) continue;
            auto* pixel = &framebuffer[(std::size_t(pixel_y) * std::size_t(screen_w) + std::size_t(pixel_x)) * 4];
            if (pl2 && pixel[0] == 0 && pixel[1] == 0 && pixel[2] == 0) {
                // Fast path: black bg => additive result == fg palette entry.
                const auto& out = pl2->base_palette()[idx];
                pixel[0] = out.r; pixel[1] = out.g; pixel[2] = out.b;
            } else {
                const auto colour = pal[idx];
                pixel[0] = std::uint8_t(std::min(255, int(pixel[0]) + int(colour.r)));
                pixel[1] = std::uint8_t(std::min(255, int(pixel[1]) + int(colour.g)));
                pixel[2] = std::uint8_t(std::min(255, int(pixel[2]) + int(colour.b)));
            }
        }
    }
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

void blit_dc6_grid(std::vector<std::uint8_t>& framebuffer,   // 0x4fd1f0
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
