// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>

namespace d2d::client {

// The byte game.exe's registry value "Diablo II\Aux Battle.net" holds
// ("216.148.246.<n>") once `unlocked` cinematics are (cinematics_unlocked):
// FUN_00482ca0 writes one byte per level, Terror's End and Search for Baal
// (5 and 6) both 0xb2; FUN_0042fa40's first write is 0x22.
inline constexpr std::uint8_t cinematics_bits(int unlocked) {
    switch (unlocked) {
    case 2: return 0x26;
    case 3: return 0x62;
    case 4: return 0x2a;
    case 5:
    case 6: return 0xb2;
    case 7: return 0x23;
    default: return 0x22;
    }
}

// FUN_0042fab0: startup plays D2X_Intro (FUN_004334e0) only with 0x10 set
// and 0x80 clear. No byte cinematics_bits gives has that
// (tools/emu/aux_bnet_bits.py): only a writer outside game.exe could.
inline constexpr bool startup_lod_intro_due(std::uint8_t bits) {
    return (bits & 0x10) != 0 && (bits & 0x80) == 0;
}

}  // namespace d2d::client
