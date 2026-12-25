// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

namespace d2d::client::touch {

struct IconRect {
    int x = 0;
    int y = 0;
    int width = 0;
    int height = 0;
    float scale = 0.f;
};

/** Fit art inside the button's circular interior without changing its aspect ratio. */
inline IconRect circular_icon_rect(float x, float y, float width, float height,
                                   float art_width, float art_height, float rim = 3.f) {
    if (width <= 0.f || height <= 0.f || art_width <= 0.f || art_height <= 0.f) return {};
    const float diameter = std::max(0.f, std::min(width, height) - 2.f * rim);
    if (diameter <= 0.f) return {};
    const float scale = diameter / std::max(art_width, art_height);
    const int dest_width = std::max(1, int(std::lround(art_width * scale)));
    const int dest_height = std::max(1, int(std::lround(art_height * scale)));
    return { int(std::lround(x + (width - float(dest_width)) * .5f)),
             int(std::lround(y + (height - float(dest_height)) * .5f)), dest_width, dest_height, scale };
}

/** Pixel-center clip against the button's circular interior, leaving its rim visible. */
inline bool inside_icon_circle(int pixel_x, int pixel_y, float x, float y,
                               float width, float height, float rim = 3.f) {
    const float radius = std::max(0.f, std::min(width, height) * .5f - rim);
    const float dx = float(pixel_x) + .5f - (x + width * .5f);
    const float dy = float(pixel_y) + .5f - (y + height * .5f);
    return radius > 0.f && dx * dx + dy * dy <= radius * radius;
}

struct IndexedIcon {
    int left = 0, top = 0, width = 0;
    std::vector<std::uint8_t> pixels;                 // palette indices, row by row, 0 see-through
};

// Nearest-neighbor indexed art, clipped inside the control's rim; no pixels when there's nothing to draw.
inline IndexedIcon circular_icon(float x, float y, float box_width, float box_height,
                                 std::span<const std::uint8_t> art, int art_width, int art_height, float rim = 3.f) {
    if (art_width <= 0 || art_height <= 0 || art.size() < std::size_t(art_width) * std::size_t(art_height)) return {};
    const auto destination = circular_icon_rect(x, y, box_width, box_height, float(art_width), float(art_height), rim);
    if (destination.scale <= 0.f) return {};
    IndexedIcon icon{ destination.x, destination.y, destination.width, std::vector<std::uint8_t>(std::size_t(destination.width) * std::size_t(destination.height)) };
    for (int row = 0; row < destination.height; ++row)
        for (int column = 0; column < destination.width; ++column) {
            if (!inside_icon_circle(destination.x + column, destination.y + row, x, y, box_width, box_height, rim)) continue;
            const int source_x = std::min(art_width - 1, int(float(column) / destination.scale));
            const int source_y = std::min(art_height - 1, int(float(row) / destination.scale));
            icon.pixels[std::size_t(row) * std::size_t(destination.width) + std::size_t(column)] = art[std::size_t(source_y) * std::size_t(art_width) + std::size_t(source_x)];
        }
    return icon;
}

} // namespace d2d::client::touch
