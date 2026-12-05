// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for pops.hpp.
#include "pops.hpp"

#include <ds1.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::drlg {

// FUN_00667970 (DRLG\Preset.cpp), for a preset whose LvlPrest Pops (record
// +0x38) isn't 0: every wall layer in turn, rows then columns, short of the
// DS1's last row and column (preset +0xc / +0x10, one less than its stride).
// A wall of orientation 10 or 11 with style 8..29 is a zone's marker: the
// first of a style starts a zone (+0x44 the style, +0x48 the word's bits
// 8..15, the roof style it hides, its +0x50 entry's +0 / +4 the first
// corner); each later one of that style sets the entry's +8 / +0xc, the
// second corner, the last one winning. A style
// seen once keeps (0, 0) as its second corner (the arrays are zeroed).
// FUN_00666e00 then makes each pair a rect from the preset's origin (+0x10,
// +0x14): the lesser x and y, the width and height between them inclusive,
// and the id style / 4 - 1, so styles 12 and 13 (Lut Gholein's palace and
// its stairs) share id 2. The zone count isn't bounded by Pops here: game.exe
// sizes its arrays by Pops and writes past them if a DS1 has more styles.
std::vector<PopZone> pop_zones(const d2d::ds1::Map& map, int origin_x, int origin_y) {
    struct Corners { int style, roof, first_x, first_y, second_x = 0, second_y = 0; };
    std::vector<Corners> found;
    const int wide = map.width() - 1, high = map.height() - 1;
    for (const auto& layer : map.walls())
        for (int y = 0; y < high; ++y)
            for (int x = 0; x < wide; ++x) {
                const auto& cell = layer.cells[std::size_t(y) * std::size_t(map.width()) + std::size_t(x)];
                const std::uint32_t word = d2d::ds1::Map::word(cell);
                const int style = int((word >> 20) & 0x3f);
                if ((cell.wall_type != 10 && cell.wall_type != 11) || style < 8 || style > 29) continue;
                const auto seen = std::ranges::find(found, style, &Corners::style);
                if (seen != found.end()) {
                    seen->second_x = x;
                    seen->second_y = y;
                } else {
                    found.push_back({ style, int((word >> 8) & 0xff), x, y });
                }
            }
    std::vector<PopZone> zones;
    zones.reserve(found.size());
    for (const auto& corners : found) {
        const int left = std::min(corners.first_x, corners.second_x), top = std::min(corners.first_y, corners.second_y);
        zones.push_back({ corners.style / 4 - 1, corners.roof, origin_x + left, origin_y + top,
                          std::max(corners.first_x, corners.second_x) - left + 1, std::max(corners.first_y, corners.second_y) - top + 1 });
    }
    return zones;
}

}  // namespace d2d::drlg
