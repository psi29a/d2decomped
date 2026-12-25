// SPDX-License-Identifier: GPL-3.0-or-later
// The line round a shape: d2d's own mark on the foe a pad's skill will hit.
#pragma once

#include "render/draw_list.hpp"

#include <palette.hpp>

#include <array>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <span>
#include <utility>
#include <vector>

namespace d2d::client {

// Of a `width` by `height` mask (non-zero: the shape), each pixel's place: 1 on the line that touches the shape,
// 2 on its dark edge beyond that, 0 elsewhere. The shape needs 2 clear pixels to each side for a whole line.
[[nodiscard]] inline std::vector<std::uint8_t> outline_of(std::span<const std::uint8_t> mask, int width, int height) {
    std::vector<std::uint8_t> places(mask.size(), 0);
    const auto touches = [&](int x, int y, const auto& shape) {
        for (const auto& [across, down] : { std::pair{ -1, 0 }, std::pair{ 1, 0 }, std::pair{ 0, -1 }, std::pair{ 0, 1 } }) {
            const int at_x = x + across, at_y = y + down;
            if (at_x >= 0 && at_y >= 0 && at_x < width && at_y < height && shape(std::size_t(at_y) * std::size_t(width) + std::size_t(at_x))) return true;
        }
        return false;
    };
    for (const int ring : { 1, 2 })
        for (int y = 0; y < height; ++y)
            for (int x = 0; x < width; ++x) {
                const std::size_t place = std::size_t(y) * std::size_t(width) + std::size_t(x);
                if (mask[place] != 0 || places[place] != 0) continue;
                if (touches(x, y, [&](std::size_t beside) { return ring == 1 ? mask[beside] != 0 : places[beside] == 1; })) places[place] = std::uint8_t(ring);
            }
    return places;
}

// d2d's own marks on the world: a picture the list keeps, `width` across, of kMarkLine in `colour`, kMarkShade that
// leaves a third of what's under it, and kMarkBlack. No row at or past `bottom`.
inline constexpr std::uint8_t kMarkLine = 1, kMarkShade = 2, kMarkBlack = 3;
inline void list_mark(DrawList& list, std::vector<std::uint8_t> picture, int width, int left, int top, d2d::palette::Rgba colour, int bottom = INT_MAX) {
    if (width <= 0 || picture.empty()) return;
    std::array<d2d::palette::Rgba, 256> colours{};                                 // all black but the line
    colours[kMarkLine] = colour;
    const auto& palette = list.palettes.emplace_back(colours);
    auto& shade = list.pictures.emplace_back(picture.size(), std::uint8_t{ 0 });
    for (std::size_t at = 0; at < picture.size(); ++at)
        if (picture[at] == kMarkShade) { shade[at] = kMarkShade; picture[at] = 0; }
    const auto& line = list.pictures.emplace_back(std::move(picture));
    constexpr int kTwoThirds = 170;                                  // of 255, black over what's there
    Draw draw{ .pixels = shade.data(), .width = width, .height = int(line.size()) / width, .left = left, .top = top, .bottom = bottom, .palettes = &palette,
               .hole = &list.holes.emplace_back(), .alpha = kTwoThirds, .mix = Mix::hole };
    list.draws.push_back(draw);
    draw.pixels = line.data();
    draw.hole = nullptr;
    draw.mix = Mix::opaque;
    list.draws.push_back(draw);
}

}  // namespace d2d::client
