// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace d2d::net::d2gs {

// A refused join's row in game.exe's message table (0x70f384) by S->C 0xb4's reason (FUN_0045c850; tools/emu/refuse_reason.py).
[[nodiscard]] constexpr int refusal_row(std::uint32_t reason) {
    if (reason >= 1 && reason <= 6) return int(reason) - 1;
    if (reason >= 7 && reason <= 0x15) return int(reason) + 3;
    if (reason >= 0x17 && reason <= 0x1a) return int(reason) + 2;
    return 9;
}

// The string it shows: an expansion character's rows 0x14 and 0x15 name Baal (FUN_0044cb60).
[[nodiscard]] constexpr std::uint16_t refusal_string(std::uint32_t reason, bool expansion) {
    constexpr std::array<std::uint16_t, 29> kShown = {
        0x14f5, 0x14f6, 0x14f7, 0x14f8, 0x14f9, 0x14fb, 0x14fa, 0x14ed, 0x14ee, 0x14fc, 0x14fd, 0x14fe, 0x14ff, 0x1500, 0x1501,
        0x1502, 0x1503, 0x1504, 0x1505, 0x14f0, 0x14f4, 0x14f3, 0x14f2, 0x14f1, 0x14ef, 0x2775, 0x2776, 0x14fa, 0x14fb };
    const int row = refusal_row(reason);
    if (expansion && row == 0x14) return 0x5522;
    if (expansion && row == 0x15) return 0x5521;
    return kShown[std::size_t(row)];
}

}  // namespace d2d::net::d2gs
