// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The client light grid's pieces against game.exe (light_grid_cases.inc, tools/emu/light_grid.py): a light's reach
// (FUN_004740d0, light_distance), a rectangle filled (FUN_004744b0, LightGrid::fill: an FNV-1a hash of every
// intensity, then every blocked byte, after) and the entry under a point clamped to the edge (FUN_00475aa0,
// LightGrid::at). Fills and lookups start from the pattern the script makes: entry i at (i * 37 + 11) & 0xff,
// blocked when i % 3 is 0.
#include <light.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

struct GridCase { int kind, first, second, third, fourth, fifth; std::uint32_t answer; };

constexpr GridCase kCases[] = {
#include "light_grid_cases.inc"
};

d2d::rules::LightGrid patterned(int origin_x, int origin_y) {
    d2d::rules::LightGrid grid;
    grid.reset(origin_x + grid.grid_size / 2, origin_y + grid.grid_size / 2, 0);
    for (std::size_t index = 0; index < grid.values.size(); ++index) {
        grid.values[index] = std::uint8_t((index * 37 + 11) & 0xff);
        grid.blocked[index] = std::uint8_t(index % 3 == 0);
    }
    return grid;
}

std::uint32_t fnv(const d2d::rules::LightGrid& grid) {
    std::uint32_t value = 0x811c9dc5;
    for (const auto byte : grid.values) value = (value ^ byte) * 0x01000193;
    for (const auto byte : grid.blocked) value = (value ^ byte) * 0x01000193;
    return value;
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        std::uint32_t answer = 0;
        if (row.kind == 0) answer = std::uint32_t(d2d::rules::light_distance(row.first, row.second));
        else if (row.kind == 1) {
            auto grid = patterned(0, 0);
            grid.fill(row.first, row.second, row.third, row.fourth, row.fifth);
            answer = fnv(grid);
        } else {
            const auto grid = patterned(row.third, row.fourth);
            answer = std::uint32_t(grid.at(row.first >> 3, row.second >> 3));
        }
        if (answer != row.answer) {
            std::fprintf(stderr, "kind %d (%d, %d, %d, %d, %d): d2d %u, game.exe %u\n", row.kind, row.first, row.second, row.third, row.fourth, row.fifth,
                         answer, row.answer);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d distances, fills and lookups as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_light_grid: %s\n", error.what());
    return 1;
}
