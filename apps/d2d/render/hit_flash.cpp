// SPDX-License-Identifier: GPL-3.0-or-later
#include "render/hit_flash.hpp"

#include "render/draw_list.hpp"

#include <dcc.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

// FUN_004aff60's commands 6 and 0x12 set unit +0x58 to 3 (FUN_00464c90), and each draw takes one off (FUN_00464c40). game.exe
// draws a frame a tick; d2d may draw more, so the three are ticks here.
bool hit_flashes(std::string_view mode, std::uint32_t since_ms) {
    return (mode == "GH" || mode == "BL") && since_ms < 3 * 40;
}

// FUN_0046ed50.
FlashColour life_tint(bool interact, int life, int max_life) {
    if (interact) return { 0, 0, 0xc0 };
    if (max_life == 0) return { 0, 0xc0, 0 };
    const auto percent = std::int64_t(life) * 100 / max_life;
    if (percent < 0x21) return { 0xe0, 0, 0 };
    if (percent < 0x42) return { 0xe0, 0xe0, 0 };
    return { 0, 0xc0, 0 };
}

d2d::palette::Palette flash_palette(const d2d::palette::Palette& pal, const FlashColour& colour) {
    std::array<d2d::palette::Rgba, 256> colours{};
    colours.fill(pal[pal.nearest(colour[0], colour[1], colour[2])]);
    return d2d::palette::Palette(colours);
}

// Glide's FUN_0050b720 and Direct3D's FUN_006b7090: a pixel left and down of the cel's bottom left, 2 wider and taller, at
// 0x40 of 255 over what's there.
void list_hit_flash(DrawList& list, const d2d::dcc::Frame& frame, const d2d::palette::Palette& palette, int anchor_x, int anchor_y, int bottom) {
    if (frame.width <= 0 || frame.height <= 0) return;
    const int width = frame.width + 2, height = frame.height + 2;
    std::vector<std::uint8_t> shape(std::size_t(width) * std::size_t(height));
    for (int row = 0; row < height; ++row) {
        const auto* from = frame.pixels.data() + std::ptrdiff_t(row * frame.height / height) * frame.width;
        auto* onto = shape.data() + std::ptrdiff_t(row) * width;
        for (int column = 0; column < width; ++column) onto[column] = from[column * frame.width / width];
    }
    const auto& kept = list.loose.emplace_back(std::move(shape));
    list.draws.push_back({ .pixels = kept.data(), .width = width, .height = height, .left = anchor_x + frame.box_left - 1, .top = anchor_y + frame.box_top - 1,
                           .bottom = bottom, .palettes = &palette, .mix = Mix::share, .share = { .keep = 255 - 0x40, .colour = 0x40, .parts = 255 } });
}

}  // namespace d2d::client
