// SPDX-License-Identifier: GPL-3.0-or-later
#include "belt_column.hpp"

#include <d2s_items.hpp>

#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::rules {

// FUN_0055edc0 (ItemMode.cpp 0x1313; fastcall: the game, the owner, the
// box that emptied). Its column is index & 3 (0x55edc8; the two clamps
// after it change nothing). It walks rows 0..3 (boxes column + 4 x row,
// FUN_0063c7f0) and counts the items it finds; an item whose row is
// above that count goes to box column + 4 x count (FUN_0063c4f0), its
// flags 0x400 and 1 set and 0x4000 cleared, and its old box emptied
// (FUN_0063c550). So every gap in the column closes, not only the one
// that emptied. Callers: the belt to the cursor (FUN_00562250, C->S
// 0x24), a belt use (FUN_00562390, 0x26 and the scroll and potion reads)
// and the thief mod's steal (FUN_005a30e0, unreachable: stubs.md).
// tools/emu/belt_column.py runs it.
std::vector<std::pair<int, int>> belt_column_moves(std::uint32_t index, std::uint32_t occupied) {
    const int column = int(index & 3u);
    std::vector<std::pair<int, int>> moves;
    int packed = 0;
    for (int row = 0; row < 4; ++row) {
        const int box = column + 4 * row;
        if ((occupied >> box & 1u) == 0) continue;
        if (packed != row) moves.emplace_back(box, column + 4 * packed);
        ++packed;
    }
    return moves;
}

void belt_column_drop(std::vector<d2d::d2s::Item>& items, int box) {
    if (box < 0) return;
    std::uint32_t occupied = 0;
    for (const auto& item : items)
        if (item.location == d2d::d2s::item_location::kBelt && item.column >= 0 && item.column < 16) occupied |= 1u << item.column;
    for (const auto& [source, target] : belt_column_moves(std::uint32_t(box), occupied))
        for (auto& item : items)
            if (item.location == d2d::d2s::item_location::kBelt && item.column == source) { item.column = target; break; }
}

}  // namespace d2d::rules
