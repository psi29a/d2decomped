// SPDX-License-Identifier: GPL-3.0-or-later
// What of a monster's AI outlives its room being put away (inactive-monsters.md "What it keeps").
#pragma once

#include <array>
#include <cstddef>

namespace d2d::rules {

struct LeftBehind {
    int row = -1, base = -1;                    // its MonStats row, and that row's BaseId
    std::array<int, 3> scratch{};               // its think's words (AI control +0x14, +0x18, +0x1c)
    bool no_exp = false, no_drop = false;       // unit flags 0x4000000 and 0x20000
};

// The monster made anew from its record: FUN_00541fe0 writes the record's word +0x4c and its flags +0x50, FUN_00541e20 reads
// them back into a control that starts at 0. One word is kept, a sand maggot's third or Baal's first on his throne. It takes
// the place of the mark that says +0x50 holds unit flags, as a doom knight's (rows 0x137, 0x138) part does, so theirs give
// experience again; no drop has its own bit in the record (+0x10).
constexpr LeftBehind back_from_record(LeftBehind left) {
    constexpr int kSandMaggot = 68, kBaalThrone = 543, kAbyssKnight = 311, kOblivionKnight = 312;
    const std::array<int, 3> had = left.scratch;
    const bool knight = left.row == kAbyssKnight || left.row == kOblivionKnight;   // its part is written last, over any word
    left.scratch = {};
    if (left.base == kSandMaggot && !knight) left.scratch[2] = had[2];
    else if (left.base == kBaalThrone && !knight) left.scratch[0] = had[0];
    if (left.base == kSandMaggot || left.base == kBaalThrone || knight) left.no_exp = false;
    return left;
}

}  // namespace d2d::rules
