// SPDX-License-Identifier: GPL-3.0-or-later
// The line round a shape: d2d's own mark on the foe a pad's skill will hit.
#pragma once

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

}  // namespace d2d::client
