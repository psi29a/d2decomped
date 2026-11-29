// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// game.exe's "Aux Battle.net" byte per level (FUN_00482ca0) and the
// startup LoD intro test (FUN_0042fab0); tools/emu/aux_bnet_bits.py checks
// game.exe's side.
#include <frontend/cinematics_rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using d2d::client::cinematics_bits;
using d2d::client::startup_lod_intro_due;

int main() try {
    // The bytes FUN_00482ca0 writes (0x482d67..0x482d8a) and FUN_0042fa40's 0x22.
    assert(cinematics_bits(1) == 0x22);
    assert(cinematics_bits(2) == 0x26);
    assert(cinematics_bits(3) == 0x62);
    assert(cinematics_bits(4) == 0x2a);
    assert(cinematics_bits(5) == 0xb2);
    assert(cinematics_bits(6) == 0xb2);
    assert(cinematics_bits(7) == 0x23);

    // FUN_0042fab0 over every byte: 0x10 set, 0x80 clear.
    for (int bits = 0; bits < 256; ++bits)
        assert(startup_lod_intro_due(std::uint8_t(bits)) == ((bits & 0x10) != 0 && (bits & 0x80) == 0));
    assert(startup_lod_intro_due(0x32));
    assert(!startup_lod_intro_due(0xb2));

    // So no level game.exe writes plays the LoD intro at startup.
    for (int unlocked = 1; unlocked <= 7; ++unlocked)
        assert(!startup_lod_intro_due(cinematics_bits(unlocked)));
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
