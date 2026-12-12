// SPDX-License-Identifier: GPL-3.0-or-later
// A belt column dropping after one of its boxes empties (FUN_0055edc0):
// each item left in the column moves down to the lowest free row, in
// order. tests/test_belt_column.cpp checks it against game.exe.
#pragma once

#include <d2s_items.hpp>

#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::rules {

// The moves {from box, to box} that pack box `index`'s column (index & 3)
// down, given the occupied boxes as bits (bit b = box b), in order.
std::vector<std::pair<int, int>> belt_column_moves(std::uint32_t index, std::uint32_t occupied);

// Box `box` of the belt has just emptied: the belt items above in its
// column move down (belt_column_moves on `items`).
void belt_column_drop(std::vector<d2d::d2s::Item>& items, int box);

}  // namespace d2d::rules
