// SPDX-License-Identifier: GPL-3.0-or-later
#include "level.hpp"

#include <cstdint>
#include <functional>
#include <optional>
#include <utility>

namespace d2d::game {

std::pair<float, float> Level::nearest_free(float x, float y) const {
    if (!unit_blocked(x, y)) return { x, y };
    for (int ring = 1; ring < 200; ++ring)
        for (int i = -ring; i <= ring; ++i)
            for (auto [offset_x, offset_y] : { std::pair{ i, -ring }, std::pair{ i, ring }, std::pair{ -ring, i }, std::pair{ ring, i } })
                if (!unit_blocked(x + float(offset_x) * 0.2f, y + float(offset_y) * 0.2f))
                    return { x + float(offset_x) * 0.2f, y + float(offset_y) * 0.2f };
    return { x, y };
}

std::optional<std::pair<int, int>> Level::warp_spot(int x, int y) const {
    return warp_spot(x, y, [](int, int) { return true; });
}

std::optional<std::pair<int, int>> Level::free_area(int x, int y, int size, std::uint16_t mask, int rings,
                                                            const std::function<int(int, int)>& crowd) const {
    const int half = size >> 1, side = size * 2 + 1;
    const auto clear = [&](int centre_x, int centre_y) {
        for (int row = 0; row < side; ++row)
            for (int column = 0; column < side; ++column) {
                const int sub_x = centre_x - side / 2 + column, sub_y = centre_y - side / 2 + row;
                if (blocked((float(sub_x) + 0.5f) / 5, (float(sub_y) + 0.5f) / 5, mask & 0x0fff)) return false;
                if (crowd && (crowd(sub_x, sub_y) & mask & 0xf000)) return false;
            }
        return true;
    };
    for (int ring = 1; ring < rings; ++ring)
        for (int row = ring; row > -ring; row -= 2)
            for (int column = -ring; column < ring; column += 2)
                if (clear(x - half + column, y - half + row)) return std::pair{ x + column, y + row };
    return std::nullopt;
}

}  // namespace d2d::game
